"""Super admin: Analytics, Subscriptions, Credit Allotment and the Reports centre.

Everything is computed from live data (users, credit ledger, audits, crawls,
logs). Reports can be previewed as JSON or downloaded as CSV (Excel-ready).
"""

from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from app.database.ids import ObjectId
from app.database.ids import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.authentication.dependencies import require_super_admin
from app.authentication.roles import ROLE_USER, normalize_role
from app.config.settings import settings
from app.database.connection import get_database
from app.services.activity_log_service import log_system_event
from app.seo_analyzer.optimization_modules import MODULE_IDS, MODULES
from app.services.module_access import get_module_config, save_module_config
from app.services.subscription_service import (
    PAID_PLANS,
    evaluate_subscription,
    get_plan_catalog,
)

router = APIRouter(
    prefix="/admin",
    tags=["Super Admin: Insights"],
    dependencies=[Depends(require_super_admin)],
)

PLANS = ["basic", "professional", "business"]
USAGE_TYPES = {"deduction"}


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _utc(dt: Any) -> datetime | None:
    if not isinstance(dt, datetime):
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _range(days: int | None, date_from: str | None, date_to: str | None) -> tuple[datetime, datetime]:
    now = datetime.now(timezone.utc)
    end = now
    if date_to:
        try:
            end = datetime.fromisoformat(date_to).replace(tzinfo=timezone.utc) + timedelta(days=1) - timedelta(microseconds=1)
        except ValueError:
            raise HTTPException(status_code=422, detail="date_to must be YYYY-MM-DD")
    if date_from:
        try:
            start = datetime.fromisoformat(date_from).replace(tzinfo=timezone.utc)
        except ValueError:
            raise HTTPException(status_code=422, detail="date_from must be YYYY-MM-DD")
    else:
        start = (end - timedelta(days=(days or 30) - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    if start > end:
        raise HTTPException(status_code=422, detail="date_from must be before date_to")
    return start, end


def _in(dt: Any, start: datetime, end: datetime) -> bool:
    d = _utc(dt)
    return d is not None and start <= d <= end


def _is_customer(u: dict) -> bool:
    return normalize_role(u.get("role")) == ROLE_USER


def _monthly_value(sub: dict, catalog: dict) -> float:
    """Monthly recurring value of one active paid subscription (estimate from plan prices)."""
    if not sub["is_active"] or sub["plan"] not in PAID_PLANS:
        return 0.0
    plan = catalog[sub["plan"]]
    return float(plan["price_annual"] if sub["billing_cycle"] == "annual" else plan["price_monthly"])


def _days_left(sub: dict) -> int | None:
    exp = _utc(sub.get("expires_at"))
    if exp is None:
        return None
    return (exp - datetime.now(timezone.utc)).days


def _sub_state(sub: dict) -> str:
    if sub["plan"] not in PAID_PLANS:
        return "free"
    if sub["is_expired"]:
        return "expired"
    dl = _days_left(sub)
    if dl is not None and dl <= 7:
        return "expiring"
    return "active"


def _load(db):
    """One pass over users + ledger shared by analytics and reports."""
    users = [u for u in db.users.find({}) if _is_customer(u)]
    info: dict[str, dict] = {}
    for u in users:
        sub = evaluate_subscription(u)
        info[str(u["_id"])] = {"doc": u, "sub": sub, "plan": sub["effective_plan"]}
    tx = list(db.credit_transactions.find({}))
    return users, info, tx


def _usage(tx: list[dict], start: datetime | None = None, end: datetime | None = None):
    for t in tx:
        if t.get("transaction_type") in USAGE_TYPES and t.get("status") == "completed":
            if start is None or _in(t.get("created_at"), start, end):
                yield t


# --------------------------------------------------------------------------- #
# Analytics
# --------------------------------------------------------------------------- #
@router.get("/analytics")
def admin_analytics(
    days: int = Query(default=30, ge=1, le=730),
    date_from: str | None = None,
    date_to: str | None = None,
):
    db = get_database()
    start, end = _range(days, date_from, date_to)
    span = end - start
    prev_start, prev_end = start - span, start
    catalog = get_plan_catalog()
    users, info, tx = _load(db)
    now = datetime.now(timezone.utc)

    # ---- customers ----
    new_now = sum(1 for u in users if _in(u.get("created_at"), start, end))
    new_prev = sum(1 for u in users if _in(u.get("created_at"), prev_start, prev_end))
    active_30 = sum(1 for u in users if _in(u.get("last_login"), now - timedelta(days=30), now))
    states = Counter(_sub_state(i["sub"]) for i in info.values())
    verified = sum(1 for u in users if u.get("email_verified", True) is not False)
    mrr = sum(_monthly_value(i["sub"], catalog) for i in info.values())

    # ---- credits by plan ----
    used_range_by_user: dict[str, int] = defaultdict(int)
    req_range_by_user: dict[str, int] = defaultdict(int)
    for t in _usage(tx, start, end):
        used_range_by_user[str(t.get("user_id"))] += int(t.get("credits_deducted") or 0)
        req_range_by_user[str(t.get("user_id"))] += 1
    by_plan = {p: {"plan": p, "plan_name": catalog[p]["name"], "customers": 0, "issued": 0, "used": 0,
                   "remaining": 0, "used_in_range": 0, "ai_requests_in_range": 0,
                   "allotment_per_cycle": int(catalog[p]["initial_credits"])} for p in PLANS}
    for uid, i in info.items():
        row = by_plan[i["plan"]]
        cred = i["doc"].get("credits") or {}
        row["customers"] += 1
        row["issued"] += int(cred.get("initial", 0))
        row["used"] += int(cred.get("used", 0))
        row["remaining"] += max(0, int(cred.get("remaining", 0)))
        row["used_in_range"] += used_range_by_user.get(uid, 0)
        row["ai_requests_in_range"] += req_range_by_user.get(uid, 0)
    for row in by_plan.values():
        row["avg_used_per_customer"] = round(row["used"] / row["customers"], 1) if row["customers"] else 0
        row["utilisation_pct"] = round(100 * row["used"] / row["issued"], 1) if row["issued"] else 0

    # ---- daily series ----
    n_days = max(1, (end.date() - start.date()).days + 1)
    keys = [(start + timedelta(days=d)).strftime("%Y-%m-%d") for d in range(n_days)]
    series = {k: {"date": k, "registrations": 0, "credits_used": 0, "ai_requests": 0, "audits": 0,
                  **{f"credits_{p}": 0 for p in PLANS}} for k in keys}

    def bump(dt, field, amount=1):
        d = _utc(dt)
        if d is not None and start <= d <= end:
            k = d.strftime("%Y-%m-%d")
            if k in series:
                series[k][field] += amount

    for u in users:
        bump(u.get("created_at"), "registrations")
    op_counter: dict[tuple, dict] = {}
    for t in _usage(tx, start, end):
        amt = int(t.get("credits_deducted") or 0)
        bump(t.get("created_at"), "credits_used", amt)
        bump(t.get("created_at"), "ai_requests")
        plan = info.get(str(t.get("user_id")), {}).get("plan")
        if plan:
            bump(t.get("created_at"), f"credits_{plan}", amt)
        key = (t.get("operation_name") or "unknown", t.get("source") or "web")
        op = op_counter.setdefault(key, {"operation": key[0], "source": key[1], "requests": 0, "credits": 0})
        op["requests"] += 1
        op["credits"] += amt

    audits = list(db.reports.find({}, {"created_at": 1, "score": 1, "grade": 1, "user_id": 1}))
    audits_range = [a for a in audits if _in(a.get("created_at"), start, end)]
    for a in audits_range:
        bump(a.get("created_at"), "audits")
    scores = [a.get("score") for a in audits_range if isinstance(a.get("score"), (int, float))]
    grades = Counter(str(a.get("grade") or "N/A") for a in audits_range)

    crawls = [j for j in db.crawl_jobs.find({}, {"status": 1, "started_at": 1}) if _in(j.get("started_at"), start, end)]
    crawl_status = Counter(str(j.get("status") or "unknown") for j in crawls)

    # ---- funnel ----
    site_owners = set(str(x) for x in db.websites.distinct("user_id"))
    audit_users = set(str(a.get("user_id")) for a in audits)
    ai_users = set(str(t.get("user_id")) for t in _usage(tx))
    funnel = [
        {"stage": "Registered", "count": len(users)},
        {"stage": "Verified email", "count": verified},
        {"stage": "Added a website", "count": sum(1 for uid in info if uid in site_owners)},
        {"stage": "Ran an SEO audit", "count": sum(1 for uid in info if uid in audit_users)},
        {"stage": "Used AI", "count": sum(1 for uid in info if uid in ai_users)},
        {"stage": "Paid plan", "count": states.get("active", 0) + states.get("expiring", 0)},
    ]

    top = sorted(
        ({"id": uid, "name": i["doc"].get("name", ""), "email": i["doc"].get("email", ""),
          "company": i["doc"].get("company", ""), "plan": i["plan"],
          "used_in_range": used_range_by_user.get(uid, 0),
          "remaining": max(0, int((i["doc"].get("credits") or {}).get("remaining", 0)))}
         for uid, i in info.items() if used_range_by_user.get(uid)),
        key=lambda r: -r["used_in_range"],
    )[:10]

    low_balance = sorted(
        ({"id": uid, "name": i["doc"].get("name", ""), "email": i["doc"].get("email", ""), "plan": i["plan"],
          "remaining": max(0, int((i["doc"].get("credits") or {}).get("remaining", 0))),
          "allotment": int(catalog[i["plan"]]["initial_credits"])}
         for uid, i in info.items() if i["plan"] in PAID_PLANS),
        key=lambda r: r["remaining"],
    )
    low_balance = [r for r in low_balance if r["allotment"] and r["remaining"] <= 0.1 * r["allotment"]][:10]

    total_used_range = sum(used_range_by_user.values())
    return {
        "range": {"from": start.date().isoformat(), "to": end.date().isoformat(), "days": n_days},
        "currency": str(settings.CURRENCY or "USD").upper(),
        "kpis": {
            "total_customers": len(users),
            "new_customers": new_now,
            "new_customers_prev": new_prev,
            "growth_pct": round(100 * (new_now - new_prev) / new_prev, 1) if new_prev else None,
            "active_last_30_days": active_30,
            "paid_customers": states.get("active", 0) + states.get("expiring", 0),
            "free_customers": states.get("free", 0),
            "expired_subscriptions": states.get("expired", 0),
            "expiring_in_7_days": states.get("expiring", 0),
            "verified_customers": verified,
            "pending_registrations": db.pending_registrations.count_documents({}),
            "mrr_estimate": round(mrr, 2),
            "arr_estimate": round(mrr * 12, 2),
            "credits_used_in_range": total_used_range,
            "ai_requests_in_range": sum(req_range_by_user.values()),
            "audits_in_range": len(audits_range),
            "avg_seo_score": round(sum(scores) / len(scores), 1) if scores else None,
        },
        "credits_by_plan": list(by_plan.values()),
        "series": list(series.values()),
        "ai_by_operation": sorted(op_counter.values(), key=lambda r: -r["credits"]),
        "grade_distribution": [{"grade": g, "count": c} for g, c in grades.most_common()],
        "crawl_status": [{"status": s, "count": c} for s, c in crawl_status.most_common()],
        "funnel": funnel,
        "top_customers": top,
        "low_balance": low_balance,
    }


# --------------------------------------------------------------------------- #
# Subscriptions
# --------------------------------------------------------------------------- #
@router.get("/subscriptions")
def admin_subscriptions(plan: str = "all", state: str = "all", search: str = ""):
    db = get_database()
    catalog = get_plan_catalog()
    _, info, _ = _load(db)
    q = search.strip().lower()
    rows, counts = [], Counter()
    for uid, i in info.items():
        u, sub = i["doc"], i["sub"]
        st = _sub_state(sub)
        counts[st] += 1
        if plan != "all" and sub["plan"] != plan:
            continue
        if state != "all" and st != state:
            continue
        if q and not any(q in str(u.get(f, "")).lower() for f in ("name", "email", "company")):
            continue
        cred = u.get("credits") or {}
        rows.append({
            "id": uid, "name": u.get("name", ""), "email": u.get("email", ""), "company": u.get("company", ""),
            "plan": sub["plan"], "plan_name": sub["plan_name"], "effective_plan": sub["effective_plan"],
            "billing_cycle": sub["billing_cycle"], "state": st, "started_at": sub["started_at"],
            "expires_at": sub["expires_at"], "days_left": _days_left(sub),
            "monthly_value": _monthly_value(sub, catalog),
            "credits_remaining": max(0, int(cred.get("remaining", 0))), "credits_used": int(cred.get("used", 0)),
        })
    order = {"expiring": 0, "expired": 1, "active": 2, "free": 3}
    rows.sort(key=lambda r: (order[r["state"]], r["days_left"] if r["days_left"] is not None else 10**6))
    return {"subscriptions": rows, "total": len(rows), "counts": dict(counts),
            "currency": str(settings.CURRENCY or "USD").upper()}


class ExtendRequest(BaseModel):
    days: int = Field(ge=1, le=3650)


@router.post("/subscriptions/{user_id}/extend")
def admin_extend_subscription(user_id: str, data: ExtendRequest, current_admin: dict = Depends(require_super_admin)):
    db = get_database()
    try:
        oid = ObjectId(user_id)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="Invalid user id")
    user = db.users.find_one({"_id": oid})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    sub = evaluate_subscription(user)
    if sub["plan"] not in PAID_PLANS:
        raise HTTPException(status_code=400, detail="Only paid plans have an expiry date. Change the plan first.")
    now = datetime.now(timezone.utc)
    base = max(_utc(sub.get("expires_at")) or now, now)
    new_exp = base + timedelta(days=data.days)
    db.users.update_one({"_id": oid}, {"$set": {"subscription.expires_at": new_exp, "subscription.status": "active"}})
    log_system_event("admin_extend_subscription", f"Admin extended {user.get('email')} by {data.days} days",
                     user_id=current_admin["id"], user_email=current_admin["email"],
                     metadata={"target_user_id": user_id, "target_email": user.get("email"), "days": data.days,
                               "new_expires_at": new_exp.isoformat()}, db=db)
    return {"message": f"Extended to {new_exp.date().isoformat()}", "expires_at": new_exp}


# --------------------------------------------------------------------------- #
# Credit allotment (bulk, by subscription plan)
# --------------------------------------------------------------------------- #
class AllotRequest(BaseModel):
    plan: str = Field(default="all", pattern="^(all|basic|professional|business)$")
    mode: str = Field(pattern="^(add|set|plan_default)$")
    amount: int = Field(default=0, ge=0, le=1_000_000)
    only_active: bool = True
    user_ids: list[str] = Field(default_factory=list, max_length=5000)
    reason: str = Field(default="", max_length=300)
    dry_run: bool = True


def _target_after(mode: str, amount: int, before: int, allotment: int) -> int:
    if mode == "add":
        return before + amount
    if mode == "set":
        return amount
    return max(before, allotment)  # plan_default: top up to the plan's allotment, never take away


@router.post("/credit-allotment")
def admin_credit_allotment(data: AllotRequest, current_admin: dict = Depends(require_super_admin)):
    if data.mode == "add" and data.amount <= 0:
        raise HTTPException(status_code=422, detail="Amount must be greater than 0 for 'add'")
    db = get_database()
    catalog = get_plan_catalog()
    _, info, _ = _load(db)
    wanted = set(data.user_ids)

    targets = []
    for uid, i in info.items():
        if wanted and uid not in wanted:
            continue
        if data.plan != "all" and i["plan"] != data.plan:
            continue
        if data.only_active and str(i["doc"].get("status") or "active").lower() != "active":
            continue
        cred = i["doc"].get("credits") or {}
        before = max(0, int(cred.get("remaining", 0)))
        allot = int(catalog[i["plan"]]["initial_credits"])
        after = _target_after(data.mode, data.amount, before, allot)
        targets.append({"id": uid, "name": i["doc"].get("name", ""), "email": i["doc"].get("email", ""),
                        "plan": i["plan"], "before": before, "after": after, "change": after - before})

    changing = [t for t in targets if t["change"] != 0]
    summary = {
        "matched_customers": len(targets),
        "customers_changing": len(changing),
        "credits_added": sum(t["change"] for t in changing if t["change"] > 0),
        "credits_removed": -sum(t["change"] for t in changing if t["change"] < 0),
    }
    if data.dry_run:
        return {"dry_run": True, "summary": summary, "preview": changing[:200]}

    now = datetime.now(timezone.utc)
    batch_id = str(ObjectId())
    applied = 0
    for t in changing:
        oid = ObjectId(t["id"])
        for _ in range(3):  # optimistic: only apply if the balance didn't move meanwhile
            doc = db.users.find_one({"_id": oid})
            if not doc:
                break
            before = max(0, int((doc.get("credits") or {}).get("remaining", 0)))
            allot = int(catalog[info[t["id"]]["plan"]]["initial_credits"])
            after = _target_after(data.mode, data.amount, before, allot)
            change = after - before
            if change == 0:
                break
            update: dict[str, Any] = {"$set": {"credits.remaining": after}}
            if change > 0:
                update["$inc"] = {"credits.initial": change}
            res = db.users.update_one({"_id": oid, "credits.remaining": doc.get("credits", {}).get("remaining", 0)}, update)
            if res.matched_count:
                db.credit_transactions.insert_one({
                    "user_id": t["id"], "user_email": t["email"], "operation_name": f"admin_allotment_{data.mode}",
                    "transaction_type": "credit_grant" if change > 0 else "admin_deduction",
                    "credits_before": before, "credits_deducted": max(0, -change), "credits_added": max(0, change),
                    "credits_after": after, "status": "completed", "source": "admin",
                    "metadata": {"batch_id": batch_id, "reason": data.reason, "plan": t["plan"],
                                 "admin_email": current_admin["email"]},
                    "created_at": now,
                })
                applied += 1
                break

    db.credit_allotments.insert_one({
        "batch_id": batch_id, "plan": data.plan, "mode": data.mode, "amount": data.amount,
        "only_active": data.only_active, "targeted_users": len(wanted), "reason": data.reason,
        "customers_changed": applied, "credits_added": summary["credits_added"],
        "credits_removed": summary["credits_removed"], "admin_id": current_admin["id"],
        "admin_email": current_admin["email"], "created_at": now,
    })
    log_system_event("credit_allotment", f"Bulk credit allotment ({data.mode}) for plan '{data.plan}': {applied} customers",
                     user_id=current_admin["id"], user_email=current_admin["email"],
                     metadata={"batch_id": batch_id, **summary, "applied": applied}, db=db)
    return {"dry_run": False, "batch_id": batch_id, "applied": applied, "summary": summary}


@router.get("/credit-allotment/history")
def admin_credit_allotment_history(limit: int = Query(default=50, ge=1, le=500)):
    db = get_database()
    rows = list(db.credit_allotments.find({}).sort("created_at", -1).limit(limit))
    for r in rows:
        r["id"] = str(r.pop("_id"))
    return {"history": rows}


# --------------------------------------------------------------------------- #
# Reports centre
# --------------------------------------------------------------------------- #
ReportFn = Callable[[Any, datetime, datetime, str], tuple[list[str], list[list[Any]]]]
REPORTS: dict[str, dict[str, Any]] = {}


def report(key: str, title: str, category: str, description: str, dated: bool = True):
    def wrap(fn: ReportFn):
        REPORTS[key] = {"key": key, "title": title, "category": category, "description": description,
                        "uses_dates": dated, "fn": fn}
        return fn
    return wrap


def _fmt(v: Any) -> Any:
    if isinstance(v, datetime):
        return _utc(v).strftime("%Y-%m-%d %H:%M")
    if isinstance(v, ObjectId):
        return str(v)
    if isinstance(v, float):
        return round(v, 2)
    if v is None:
        return ""
    return v


def _plan_ok(plan_filter: str, plan: str) -> bool:
    return plan_filter in ("", "all") or plan == plan_filter


@report("customers", "Customer list", "Customers", "Every registered customer with plan, credits, websites and audits.", dated=False)
def r_customers(db, start, end, plan):
    _, info, tx = _load(db)
    sites = Counter(str(w.get("user_id")) for w in db.websites.find({}, {"user_id": 1}))
    audits = Counter(str(a.get("user_id")) for a in db.reports.find({}, {"user_id": 1}))
    rows = []
    for uid, i in info.items():
        if not _plan_ok(plan, i["plan"]):
            continue
        u, sub, c = i["doc"], i["sub"], i["doc"].get("credits") or {}
        rows.append([u.get("name"), u.get("email"), u.get("company"), sub["plan_name"], _sub_state(sub),
                     sub["billing_cycle"], u.get("status", "active"), "yes" if u.get("email_verified", True) is not False else "no",
                     u.get("created_at"), u.get("last_login"), c.get("initial", 0), c.get("used", 0), c.get("remaining", 0),
                     sites[uid], audits[uid]])
    return (["Name", "Email", "Company", "Plan", "Subscription", "Billing", "Account", "Verified", "Registered",
             "Last login", "Credits issued", "Credits used", "Credits left", "Websites", "Audits"], rows)


@report("registrations", "Registrations by day", "Customers", "New sign-ups per day, split by current plan.")
def r_registrations(db, start, end, plan):
    _, info, _ = _load(db)
    days = defaultdict(lambda: Counter())
    for i in info.values():
        if _in(i["doc"].get("created_at"), start, end) and _plan_ok(plan, i["plan"]):
            days[_utc(i["doc"]["created_at"]).strftime("%Y-%m-%d")][i["plan"]] += 1
    rows = [[d, sum(c.values()), c["basic"], c["professional"], c["business"]] for d, c in sorted(days.items())]
    return (["Date", "Total", "Basic", "Professional", "Business"], rows)


@report("companies", "Companies", "Customers", "Customers grouped by company with usage totals.", dated=False)
def r_companies(db, start, end, plan):
    _, info, _ = _load(db)
    sites = Counter(str(w.get("user_id")) for w in db.websites.find({}, {"user_id": 1}))
    agg: dict[str, dict] = {}
    for uid, i in info.items():
        if not _plan_ok(plan, i["plan"]):
            continue
        name = " ".join(str(i["doc"].get("company") or "").split()) or "No company"
        a = agg.setdefault(name.lower(), {"name": name, "members": 0, "paid": 0, "sites": 0, "used": 0, "left": 0})
        c = i["doc"].get("credits") or {}
        a["members"] += 1
        a["paid"] += 1 if i["plan"] in PAID_PLANS else 0
        a["sites"] += sites[uid]
        a["used"] += int(c.get("used", 0))
        a["left"] += max(0, int(c.get("remaining", 0)))
    rows = [[a["name"], a["members"], a["paid"], a["sites"], a["used"], a["left"]] for a in sorted(agg.values(), key=lambda x: -x["members"])]
    return (["Company", "Members", "Paid members", "Websites", "Credits used", "Credits left"], rows)


@report("subscriptions", "Subscriptions", "Billing", "Plan, cycle, start, expiry and days left for every customer.", dated=False)
def r_subscriptions(db, start, end, plan):
    catalog = get_plan_catalog()
    _, info, _ = _load(db)
    rows = []
    for i in info.values():
        sub = i["sub"]
        if not _plan_ok(plan, sub["plan"]):
            continue
        rows.append([i["doc"].get("name"), i["doc"].get("email"), sub["plan_name"], sub["billing_cycle"], _sub_state(sub),
                     sub["started_at"], sub["expires_at"], _days_left(sub), _monthly_value(sub, catalog)])
    return (["Name", "Email", "Plan", "Billing", "State", "Started", "Expires", "Days left",
             f"Monthly value ({str(settings.CURRENCY).upper()})"], rows)


@report("revenue", "Revenue estimate by plan", "Billing",
        "Recurring revenue from active paid plans at current prices (actual payments appear once Razorpay is live).", dated=False)
def r_revenue(db, start, end, plan):
    catalog = get_plan_catalog()
    _, info, _ = _load(db)
    rows = []
    for p in PLANS:
        if not _plan_ok(plan, p):
            continue
        subs = [i["sub"] for i in info.values() if i["sub"]["plan"] == p]
        active = [s for s in subs if s["is_active"]]
        monthly = sum(1 for s in active if s["billing_cycle"] == "monthly")
        annual = sum(1 for s in active if s["billing_cycle"] == "annual")
        mrr = sum(_monthly_value(s, catalog) for s in active)
        rows.append([catalog[p]["name"], len(subs), len(active), monthly, annual,
                     catalog[p]["price_monthly"], catalog[p]["price_annual"], mrr, mrr * 12])
    cur = str(settings.CURRENCY).upper()
    return (["Plan", "Customers", "Active", "Monthly billing", "Annual billing", f"Price/month ({cur})",
             f"Price/month annual ({cur})", f"MRR ({cur})", f"ARR ({cur})"], rows)


@report("credits_by_plan", "Credit usage by plan", "Credits", "Issued, used and remaining credits per subscription plan.")
def r_credits_by_plan(db, start, end, plan):
    catalog = get_plan_catalog()
    _, info, tx = _load(db)
    used_range = defaultdict(int)
    for t in _usage(tx, start, end):
        p = info.get(str(t.get("user_id")), {}).get("plan")
        if p:
            used_range[p] += int(t.get("credits_deducted") or 0)
    rows = []
    for p in PLANS:
        if not _plan_ok(plan, p):
            continue
        members = [i for i in info.values() if i["plan"] == p]
        issued = sum(int((i["doc"].get("credits") or {}).get("initial", 0)) for i in members)
        used = sum(int((i["doc"].get("credits") or {}).get("used", 0)) for i in members)
        left = sum(max(0, int((i["doc"].get("credits") or {}).get("remaining", 0))) for i in members)
        rows.append([catalog[p]["name"], len(members), catalog[p]["initial_credits"], issued, used, used_range[p], left,
                     round(100 * used / issued, 1) if issued else 0])
    return (["Plan", "Customers", "Allotment per cycle", "Issued (all time)", "Used (all time)", "Used in range",
             "Remaining", "Utilisation %"], rows)


@report("credits_by_customer", "Credit usage by customer", "Credits", "Per-customer credits used in the range and balances.")
def r_credits_by_customer(db, start, end, plan):
    _, info, tx = _load(db)
    used, reqs = defaultdict(int), defaultdict(int)
    for t in _usage(tx, start, end):
        used[str(t.get("user_id"))] += int(t.get("credits_deducted") or 0)
        reqs[str(t.get("user_id"))] += 1
    rows = []
    for uid, i in info.items():
        if not _plan_ok(plan, i["plan"]):
            continue
        c = i["doc"].get("credits") or {}
        rows.append([i["doc"].get("name"), i["doc"].get("email"), i["doc"].get("company"), i["sub"]["plan_name"],
                     reqs[uid], used[uid], c.get("initial", 0), c.get("used", 0), c.get("remaining", 0)])
    rows.sort(key=lambda r: -r[5])
    return (["Name", "Email", "Company", "Plan", "AI requests in range", "Credits used in range", "Issued (all time)",
             "Used (all time)", "Remaining"], rows)


@report("credit_ledger", "Credit ledger", "Credits", "Every credit transaction: AI usage, grants, refunds, admin changes.")
def r_ledger(db, start, end, plan):
    _, info, tx = _load(db)
    rows = []
    for t in sorted(tx, key=lambda x: _utc(x.get("created_at")) or datetime.min.replace(tzinfo=timezone.utc), reverse=True):
        if not _in(t.get("created_at"), start, end):
            continue
        p = info.get(str(t.get("user_id")), {}).get("plan", "")
        if not _plan_ok(plan, p):
            continue
        rows.append([t.get("created_at"), t.get("user_email"), p, t.get("transaction_type"), t.get("operation_name"),
                     t.get("source"), t.get("status"), t.get("credits_before"), t.get("credits_added"),
                     t.get("credits_deducted"), t.get("credits_after"), (t.get("metadata") or {}).get("reason", "")])
    return (["Date", "Customer", "Plan", "Type", "Operation", "Source", "Status", "Before", "Added", "Deducted",
             "After", "Reason"], rows)


@report("credit_allotments", "Bulk credit allotments", "Credits", "History of bulk credit allotments by plan.")
def r_allotments(db, start, end, plan):
    rows = []
    for a in db.credit_allotments.find({}).sort("created_at", -1):
        if _in(a.get("created_at"), start, end) and _plan_ok(plan, a.get("plan", "all")):
            rows.append([a.get("created_at"), a.get("admin_email"), a.get("plan"), a.get("mode"), a.get("amount"),
                         a.get("customers_changed"), a.get("credits_added"), a.get("credits_removed"), a.get("reason")])
    return (["Date", "Admin", "Plan", "Mode", "Amount", "Customers changed", "Credits added", "Credits removed", "Reason"], rows)


@report("ai_usage", "AI usage by feature", "AI", "AI requests and credits per feature and source (web / WordPress).")
def r_ai(db, start, end, plan):
    _, info, tx = _load(db)
    agg: dict[tuple, list] = {}
    for t in _usage(tx, start, end):
        p = info.get(str(t.get("user_id")), {}).get("plan", "")
        if not _plan_ok(plan, p):
            continue
        k = (t.get("operation_name") or "unknown", t.get("source") or "web")
        a = agg.setdefault(k, [k[0], k[1], 0, 0, set()])
        a[2] += 1
        a[3] += int(t.get("credits_deducted") or 0)
        a[4].add(str(t.get("user_id")))
    failed = Counter((t.get("operation_name"), t.get("source") or "web") for t in tx
                     if t.get("status") == "failed_refunded" and _in(t.get("created_at"), start, end))
    rows = [[a[0], a[1], a[2], a[3], len(a[4]), failed.get((a[0], a[1]), 0)] for a in sorted(agg.values(), key=lambda x: -x[3])]
    return (["Feature", "Source", "Requests", "Credits used", "Customers", "Failed & refunded"], rows)


@report("websites", "Websites", "SEO", "Every registered website with owner, audits and latest score.", dated=False)
def r_websites(db, start, end, plan):
    _, info, _ = _load(db)
    latest, counts = {}, Counter()
    for r in db.reports.find({}, {"website_id": 1, "score": 1, "grade": 1, "created_at": 1}).sort("created_at", -1):
        wid = str(r.get("website_id"))
        counts[wid] += 1
        latest.setdefault(wid, r)
    rows = []
    for w in db.websites.find({}).sort("created_at", -1):
        uid = str(w.get("user_id"))
        i = info.get(uid)
        if i is None or not _plan_ok(plan, i["plan"]):
            continue
        lr = latest.get(str(w["_id"]), {})
        rows.append([w.get("name"), w.get("url"), i["doc"].get("email"), i["sub"]["plan_name"], w.get("created_at"),
                     counts[str(w["_id"])], lr.get("score", ""), lr.get("grade", ""), lr.get("created_at")])
    return (["Website", "URL", "Owner", "Plan", "Added", "Audits", "Latest score", "Latest grade", "Last audit"], rows)


@report("seo_audits", "SEO audits", "SEO", "Every audit run in the range with score, pages and issue counts.")
def r_audits(db, start, end, plan):
    _, info, _ = _load(db)
    fields = {"website_url": 1, "user_id": 1, "created_at": 1, "score": 1, "grade": 1, "total_pages_crawled": 1,
              "pages_scanned": 1, "seo_errors": 1, "critical_issues": 1, "broken_links": 1,
              "missing_meta_descriptions": 1, "avg_ttfb_ms": 1}
    rows = []
    for r in db.reports.find({}, fields).sort("created_at", -1):
        if not _in(r.get("created_at"), start, end):
            continue
        i = info.get(str(r.get("user_id")))
        if i is None or not _plan_ok(plan, i["plan"]):
            continue
        rows.append([r.get("created_at"), r.get("website_url"), i["doc"].get("email"), i["sub"]["plan_name"],
                     r.get("score"), r.get("grade"), r.get("total_pages_crawled") or r.get("pages_scanned"),
                     r.get("seo_errors"), r.get("critical_issues"), r.get("broken_links"),
                     r.get("missing_meta_descriptions"), r.get("avg_ttfb_ms")])
    return (["Date", "Website", "Owner", "Plan", "Score", "Grade", "Pages", "Issues", "Critical/high", "Broken links",
             "Missing meta desc.", "Avg TTFB (ms)"], rows)


_MODULE_SHORT = {m["id"]: m["short"] for m in MODULES}


@report("module_scores", "Module scores (SEO, GEO, AEO ...)", "SEO",
        "Every audit in the range with its score for each of the 10 optimization modules.")
def r_module_scores(db, start, end, plan):
    _, info, _ = _load(db)
    rows = []
    for r in db.reports.find({}, {"website_url": 1, "user_id": 1, "created_at": 1, "score": 1,
                                  "optimization_modules": 1}).sort("created_at", -1):
        if not _in(r.get("created_at"), start, end):
            continue
        om = r.get("optimization_modules") or {}
        res = om.get("results") or {}
        if not res:
            continue
        i = info.get(str(r.get("user_id")))
        if i is None or not _plan_ok(plan, i["plan"]):
            continue
        rows.append([r.get("created_at"), r.get("website_url"), i["doc"].get("email"), i["sub"]["plan_name"],
                     r.get("score"), om.get("overall_score")]
                    + [(res.get(mid) or {}).get("score", "") if mid in res else "—" for mid in MODULE_IDS])
    return (["Date", "Website", "Owner", "Plan", "SEO audit score", "Modules overall"]
            + [_MODULE_SHORT[m] for m in MODULE_IDS], rows)


@report("module_checks", "Module failing checks", "SEO",
        "Latest audit of each website: every failing or warning module check with its fix.")
def r_module_checks(db, start, end, plan):
    _, info, _ = _load(db)
    seen, rows = set(), []
    for r in db.reports.find({}, {"website_id": 1, "website_url": 1, "user_id": 1, "created_at": 1,
                                  "optimization_modules": 1}).sort("created_at", -1):
        if r.get("website_id") in seen or not _in(r.get("created_at"), start, end):
            continue
        res = (r.get("optimization_modules") or {}).get("results") or {}
        if not res:
            continue
        seen.add(r.get("website_id"))
        i = info.get(str(r.get("user_id")))
        if i is None or not _plan_ok(plan, i["plan"]):
            continue
        for mid in MODULE_IDS:
            for c in (res.get(mid) or {}).get("checks") or []:
                if c.get("status") in ("fail", "warn"):
                    rows.append([r.get("created_at"), r.get("website_url"), i["doc"].get("email"), _MODULE_SHORT[mid],
                                 c.get("status"), c.get("title"), c.get("detail"), c.get("affected"), c.get("fix")])
    return (["Audit date", "Website", "Owner", "Module", "Status", "Check", "Detail", "Affected", "How to fix"], rows)


@report("crawl_jobs", "Crawl jobs", "SEO", "Crawl runs with status, pages and duration.")
def r_crawls(db, start, end, plan):
    _, info, _ = _load(db)
    sites = {str(w["_id"]): w.get("url") for w in db.websites.find({}, {"url": 1})}
    rows = []
    for j in db.crawl_jobs.find({}).sort("started_at", -1):
        if not _in(j.get("started_at"), start, end):
            continue
        i = info.get(str(j.get("user_id")))
        if i is None or not _plan_ok(plan, i["plan"]):
            continue
        s, e = _utc(j.get("started_at")), _utc(j.get("completed_at"))
        rows.append([j.get("started_at"), sites.get(str(j.get("website_id")), ""), i["doc"].get("email"), j.get("status"),
                     j.get("crawled_urls", 0), j.get("failed_urls", 0), round((e - s).total_seconds()) if s and e else "",
                     j.get("error", "")])
    return (["Started", "Website", "Owner", "Status", "Pages crawled", "Pages failed", "Duration (s)", "Error"], rows)


@report("wordpress", "WordPress connections", "Platform", "Connected WordPress sites and plugin usage.", dated=False)
def r_wordpress(db, start, end, plan):
    _, info, _ = _load(db)
    rows = []
    for c in db.wordpress_connections.find({}).sort("updated_at", -1):
        i = info.get(str(c.get("user_id")))
        if i is not None and not _plan_ok(plan, i["plan"]):
            continue
        rows.append([c.get("site_domain") or c.get("site_url"), i["doc"].get("email") if i else "", c.get("status"),
                     c.get("plugin_version", ""), c.get("created_at"), c.get("updated_at")])
    return (["Site", "Owner", "Status", "Plugin version", "Connected", "Last activity"], rows)


@report("activity_logs", "Activity logs", "Platform", "All system events in the range.")
def r_logs(db, start, end, plan):
    rows = []
    for l in db.system_logs.find({}).sort("created_at", -1):
        if _in(l.get("created_at"), start, end):
            rows.append([l.get("created_at"), l.get("event_type"), l.get("severity"), l.get("user_email"),
                         l.get("source"), l.get("message")])
    return (["Date", "Event", "Severity", "User", "Source", "Message"], rows)


@report("admin_actions", "Admin audit trail", "Platform", "Every change made by super admins (plans, credits, settings, deletions).")
def r_admin_actions(db, start, end, plan):
    rows = []
    for l in db.system_logs.find({}).sort("created_at", -1):
        ev = str(l.get("event_type") or "")
        if (ev.startswith("admin_") or ev in ("settings_updated", "credit_allotment")) and _in(l.get("created_at"), start, end):
            md = l.get("metadata") or {}
            rows.append([l.get("created_at"), l.get("user_email"), ev, md.get("target_email", ""), l.get("message")])
    return (["Date", "Admin", "Action", "Customer", "Details"], rows)


@router.get("/reports-centre")
def admin_reports_catalog():
    return {"reports": [{k: v for k, v in r.items() if k != "fn"} for r in REPORTS.values()]}


@router.get("/reports-centre/{key}")
def admin_run_report(
    key: str,
    days: int = Query(default=30, ge=1, le=3650),
    date_from: str | None = None,
    date_to: str | None = None,
    plan: str = Query(default="all", pattern="^(all|basic|professional|business)$"),
    format: str = Query(default="json", pattern="^(json|csv)$"),
    limit: int = Query(default=200, ge=1, le=5000),
    current_admin: dict = Depends(require_super_admin),
):
    spec = REPORTS.get(key)
    if not spec:
        raise HTTPException(status_code=404, detail=f"Unknown report '{key}'")
    start, end = _range(days, date_from, date_to)
    columns, rows = spec["fn"](get_database(), start, end, plan)
    rows = [[_fmt(v) for v in r] for r in rows]

    if format == "csv":
        buf = io.StringIO()
        buf.write("﻿")  # BOM so Excel opens UTF-8 (₹, names) correctly
        w = csv.writer(buf)
        w.writerow(columns)
        w.writerows(rows)
        fname = f"seopilot-{key}-{start.date()}-to-{end.date()}.csv" if spec["uses_dates"] else f"seopilot-{key}-{end.date()}.csv"
        log_system_event("admin_report_export", f"Exported report '{spec['title']}' ({len(rows)} rows)",
                         user_id=current_admin["id"], user_email=current_admin["email"],
                         metadata={"report": key, "rows": len(rows)})
        return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv; charset=utf-8",
                                 headers={"Content-Disposition": f'attachment; filename="{fname}"'})

    return {
        "report": {k: v for k, v in spec.items() if k != "fn"},
        "range": {"from": start.date().isoformat(), "to": end.date().isoformat()},
        "columns": columns,
        "rows": rows[:limit],
        "total_rows": len(rows),
    }


# --------------------------------------------------------------------------- #
# Optimization modules: switch on/off, plan access, and cross-customer stats
# --------------------------------------------------------------------------- #
class ModuleConfigEntry(BaseModel):
    enabled: bool = True
    plans: list[str] = Field(default_factory=list)


class ModuleConfigUpdate(BaseModel):
    modules: dict[str, ModuleConfigEntry]


@router.get("/modules/config")
def admin_get_module_config():
    db = get_database()
    return {"catalog": MODULES, "plans": PLANS, **get_module_config(db)}


@router.put("/modules/config")
def admin_save_module_config(data: ModuleConfigUpdate, current_admin: dict = Depends(require_super_admin)):
    db = get_database()
    unknown = [m for m in data.modules if m not in MODULE_IDS]
    if unknown:
        raise HTTPException(status_code=400, detail=f"Unknown module(s): {', '.join(unknown)}")
    before = get_module_config(db)["modules"]
    saved = save_module_config(db, {k: v.model_dump() for k, v in data.modules.items()}, current_admin.get("email", ""))
    changed = [m for m in MODULE_IDS if before[m] != saved["modules"][m]]
    log_system_event(
        "admin_module_settings",
        f"Optimization module settings updated ({len(changed)} changed)",
        user_id=current_admin.get("id"),
        user_email=current_admin.get("email"),
        metadata={"action": "module_config", "changed": {m: saved["modules"][m] for m in changed}},
        db=db,
    )
    return {"message": "Module settings saved", "catalog": MODULES, "plans": PLANS, **saved}


@router.get("/modules/stats")
def admin_module_stats(days: int = Query(default=90, ge=1, le=3650)):
    """Per module: websites audited, average score, grade spread and the most common failing checks.
    Uses each website's latest audit inside the period."""
    db = get_database()
    since = datetime.now(timezone.utc) - timedelta(days=days)
    reports = db.reports.find(
        {"created_at": {"$gte": since}},
        {"website_id": 1, "website_url": 1, "user_id": 1, "optimization_modules": 1, "created_at": 1},
    ).sort("created_at", -1)

    latest_by_site: dict[str, dict] = {}
    audit_runs: Counter = Counter()
    for rep in reports:
        om = rep.get("optimization_modules") or {}
        results = om.get("results") or {}
        if not results:
            continue
        for mid in results:
            audit_runs[mid] += 1
        latest_by_site.setdefault(rep.get("website_id"), rep)

    users = {}
    user_ids = {r.get("user_id") for r in latest_by_site.values() if r.get("user_id")}
    for uid in user_ids:
        try:
            u = db.users.find_one({"_id": ObjectId(uid)}, {"email": 1, "subscription": 1})
        except (InvalidId, TypeError):
            u = None
        if u:
            users[uid] = {"email": u.get("email", ""), "plan": ((u.get("subscription") or {}).get("plan") or "basic")}

    config = get_module_config(db)["modules"]
    stats = []
    for mod in MODULES:
        mid = mod["id"]
        scores, grades, failing, sites = [], Counter(), Counter(), []
        for site_id, rep in latest_by_site.items():
            r = (rep["optimization_modules"].get("results") or {}).get(mid)
            if not r:
                continue
            if r.get("score") is not None:
                scores.append(r["score"])
                grades[r.get("grade", "N/A")] += 1
            for c in r.get("checks") or []:
                if c.get("status") == "fail":
                    failing[c.get("title", "")] += 1
            owner = users.get(rep.get("user_id"), {})
            sites.append({
                "website_id": site_id,
                "website_url": rep.get("website_url", ""),
                "owner_email": owner.get("email", ""),
                "plan": owner.get("plan", ""),
                "score": r.get("score"),
                "failed": r.get("failed", 0),
                "warnings": r.get("warnings", 0),
                "audited_at": rep.get("created_at"),
            })
        sites.sort(key=lambda s: (s["score"] is None, s["score"] if s["score"] is not None else 0))
        stats.append({
            **mod,
            **config[mid],
            "audit_runs": audit_runs[mid],
            "websites": len(sites),
            "avg_score": round(sum(scores) / len(scores)) if scores else None,
            "grades": dict(grades),
            "top_failing": [{"title": t, "websites": n} for t, n in failing.most_common(5)],
            "lowest_sites": sites[:10],
        })
    return {"days": days, "websites_with_modules": len(latest_by_site), "modules": stats}