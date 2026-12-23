"""Super Admin Dashboard API routes.

Strictly protected by backend RBAC (`require_super_admin`).
All metrics are aggregated directly from the MySQL database — zero mock data.
"""

from datetime import datetime, timedelta, timezone
from typing import Any

from app.database.ids import ObjectId
from app.database.ids import InvalidId
from app.analytics.sources import delete_everything as delete_insights
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, EmailStr, Field

from app.authentication.dependencies import require_super_admin
from app.authentication.password_policy import enforce_password_policy
from app.authentication.roles import ROLE_USER, normalize_role
from app.database.connection import get_database
from app.routers.seo_routes import rescan_technologies
from app.models.documents import create_user_document
from app.seo_analyzer.optimization_modules import MODULES
from app.services.activity_log_service import log_system_event, serialize_log
from app.services.credit_service import serialize_credit_transaction
from app.services.report_archive import delete_archives
from app.services.subscription_service import activate_subscription, evaluate_subscription


router = APIRouter(
    prefix="/admin",
    tags=["Super Admin"],
    dependencies=[Depends(require_super_admin)],
)


@router.get("/dashboard")
def admin_overview(current_admin: dict = Depends(require_super_admin)):
    """Overview analytics across users, websites, reports, crawls, credits, AI, and WordPress."""
    db = get_database()
    now = datetime.now(timezone.utc)
    thirty_days_ago = now - timedelta(days=30)

    users = list(db.users.find({}))
    total_users = len(users)
    active_users = 0
    total_credits_issued = 0
    total_credits_used = 0
    total_credits_remaining = 0
    plan_breakdown = {"basic": 0, "professional": 0, "business": 0}

    for u in users:
        st = str(u.get("status") or "active").lower()
        last_login = u.get("last_login")
        if last_login and last_login.tzinfo is None:
            last_login = last_login.replace(tzinfo=timezone.utc)
        if st == "active" and (last_login is None or last_login >= thirty_days_ago):
            active_users += 1

        sub = evaluate_subscription(u)
        eff = sub["effective_plan"]
        plan_breakdown[eff] = plan_breakdown.get(eff, 0) + 1

        cred = u.get("credits") or {}
        total_credits_issued += int(cred.get("initial", 0))
        total_credits_used += int(cred.get("used", 0))
        total_credits_remaining += max(0, int(cred.get("remaining", 0)))

    total_websites = db.websites.count_documents({})
    total_reports = db.reports.count_documents({})
    total_wp_free_reports = db.wordpress_free_reports.count_documents({})

    successful_crawls = db.crawl_jobs.count_documents({"status": {"$in": ["completed", "stopped"]}})
    failed_crawls = db.crawl_jobs.count_documents({"status": "failed"})

    # AI requests: completed deduction transactions across web & WordPress
    total_ai_requests = db.credit_transactions.count_documents({
        "transaction_type": "deduction",
        "status": "completed",
    })

    # WordPress measurable stats
    install_site_ids = set(
        db.wordpress_usage.distinct("site_id", {"site_id": {"$nin": ["", None]}})
    )
    connected_wp_sites = db.wordpress_connections.count_documents({"status": "connected"})
    for conn_sid in db.wordpress_connections.distinct("site_id", {"site_id": {"$nin": ["", None]}}):
        install_site_ids.add(conn_sid)

    # Optimization modules: latest audit per website, averaged per module
    module_audits = 0
    latest_by_site: dict[str, dict] = {}
    for rep in db.reports.find({}, {"website_id": 1, "optimization_modules": 1, "created_at": 1}).sort("created_at", -1):
        res = (rep.get("optimization_modules") or {}).get("results") or {}
        if not res:
            continue
        module_audits += 1
        latest_by_site.setdefault(rep.get("website_id"), rep)
    per_module: dict[str, list[int]] = {}
    overall_scores = []
    for rep in latest_by_site.values():
        om = rep["optimization_modules"]
        if om.get("overall_score") is not None:
            overall_scores.append(om["overall_score"])
        for mid, r in (om.get("results") or {}).items():
            if r.get("score") is not None:
                per_module.setdefault(mid, []).append(r["score"])
    module_scores = [
        {"id": m["id"], "short": m["short"], "websites": len(per_module.get(m["id"], [])),
         "avg_score": round(sum(per_module[m["id"]]) / len(per_module[m["id"]])) if per_module.get(m["id"]) else None}
        for m in MODULES
    ]

    return {
        "modules": {
            "module_audits": module_audits,
            "websites_with_modules": len(latest_by_site),
            "avg_overall_score": round(sum(overall_scores) / len(overall_scores)) if overall_scores else None,
            "per_module": module_scores,
        },
        "overview": {
            "total_registered_users": total_users,
            "active_users": active_users,
            "total_websites_registered": total_websites,
            "total_seo_reports": total_reports,
            "total_wp_reports": total_wp_free_reports,
            "total_credits_issued": total_credits_issued,
            "total_credits_used": total_credits_used,
            "total_remaining_credits": total_credits_remaining,
            "total_ai_requests": total_ai_requests,
            "total_wordpress_plugin_installations": len(install_site_ids),
            "total_connected_wordpress_websites": connected_wp_sites,
            "successful_crawls": successful_crawls,
            "failed_crawls": failed_crawls,
        },
        "plan_breakdown": plan_breakdown,
    }


@router.get("/users")
def admin_users(
    search: str | None = Query(default=None),
    plan: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    role: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
):
    """User Management listing with search, filtering, website/report counts, and credit metrics."""
    db = get_database()

    # Pre-aggregate counts per user_id from websites and reports
    website_counts = {
        row["_id"]: row["count"]
        for row in db.websites.aggregate([{"$group": {"_id": "$user_id", "count": {"$sum": 1}}}])
    }
    report_counts = {
        row["_id"]: row["count"]
        for row in db.reports.aggregate([{"$group": {"_id": "$user_id", "count": {"$sum": 1}}}])
    }

    users = list(db.users.find({}).sort("created_at", -1))
    rows: list[dict[str, Any]] = []

    q = (search or "").strip().lower()
    plan_f = (plan or "").strip().lower()
    status_f = (status_filter or "").strip().lower()
    role_f = (role or "").strip().lower()

    for u in users:
        uid = str(u["_id"])
        sub = evaluate_subscription(u)
        cred = u.get("credits") or {"initial": 0, "used": 0, "remaining": 0}
        u_role = normalize_role(u.get("role"))
        u_status = str(u.get("status") or "active").lower()

        if q and not any(q in str(u.get(f, "")).lower() for f in ("name", "email", "company")):
            continue
        if plan_f and plan_f != "all" and sub["effective_plan"] != plan_f and sub["plan"] != plan_f:
            continue
        if status_f and status_f != "all" and u_status != status_f:
            continue
        if role_f and role_f != "all" and u_role != role_f:
            continue

        rows.append({
            "id": uid,
            "name": u.get("name", ""),
            "email": u.get("email", ""),
            "company": u.get("company", ""),
            "role": u_role,
            "registration_date": u.get("created_at"),
            "last_login": u.get("last_login"),
            "subscription_plan": sub["plan"],
            "effective_plan": sub["effective_plan"],
            "subscription_status": sub["status"],
            "total_websites": int(website_counts.get(uid, 0)),
            "total_reports": int(report_counts.get(uid, 0)),
            "initial_credits": int(cred.get("initial", 0)),
            "used_credits": int(cred.get("used", 0)),
            "remaining_credits": max(0, int(cred.get("remaining", 0))),
            "account_status": u_status,
        })

    total = len(rows)
    start = (page - 1) * limit
    return {
        "users": rows[start : start + limit],
        "total": total,
        "page": page,
        "limit": limit,
    }


@router.get("/websites")
def admin_websites(
    search: str | None = Query(default=None),
    crawl_status: str | None = Query(default=None),
    plan: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
):
    """Website Monitoring with owner info, plan, crawl job status, and latest SEO issue counts."""
    db = get_database()

    users_by_id = {str(u["_id"]): u for u in db.users.find({})}

    # Latest report per website_id
    latest_reports: dict[str, dict] = {}
    for rep in db.reports.find({}, {
        "website_id": 1,
        "score": 1,
        "optimization_modules": 1,
        "technologies": 1,
        "pages_scanned": 1,
        "total_pages_crawled": 1,
        "crawl_stats": 1,
        "summary": 1,
        "created_at": 1,
    }).sort("created_at", -1):
        wid = rep.get("website_id")
        if wid and wid not in latest_reports:
            latest_reports[wid] = rep

    # Latest crawl job per website_id
    latest_jobs: dict[str, dict] = {}
    for job in db.crawl_jobs.find({}).sort("started_at", -1):
        wid = job.get("website_id")
        if wid and wid not in latest_jobs:
            latest_jobs[wid] = job

    websites = list(db.websites.find({}).sort("created_at", -1))
    rows: list[dict[str, Any]] = []

    q = (search or "").strip().lower()
    cs_filter = (crawl_status or "").strip().lower()
    plan_f = (plan or "").strip().lower()

    for site in websites:
        wid = str(site["_id"])
        owner = users_by_id.get(site.get("user_id", ""))
        owner_sub = evaluate_subscription(owner) if owner else {"plan": "basic", "effective_plan": "basic"}
        rep = latest_reports.get(wid) or {}
        job = latest_jobs.get(wid) or {}

        c_status = job.get("status") or ("completed" if rep else site.get("status", "pending"))
        crawl_stats = rep.get("crawl_stats") or {}
        summary = rep.get("summary") or {}

        pages_found = int(job.get("discovered_urls") or crawl_stats.get("discovered_urls") or rep.get("pages_scanned") or 0)
        pages_crawled = int(job.get("crawled_urls") or crawl_stats.get("crawled_urls") or rep.get("total_pages_crawled") or rep.get("pages_scanned") or 0)
        seo_issues = int(summary.get("total_issues") or 0)
        critical_issues = int(summary.get("critical") or 0) + int(summary.get("high") or 0)
        warning_issues = int(summary.get("medium") or 0)

        owner_name = owner.get("name", "Unknown") if owner else "Unknown"
        owner_email = owner.get("email", "") if owner else ""

        owner_company = (owner or {}).get("company", "")
        if q and not any(q in v.lower() for v in (str(site.get("url", "")), owner_name, owner_email, owner_company)):
            continue
        if cs_filter and cs_filter != "all" and str(c_status).lower() != cs_filter:
            continue
        if plan_f and plan_f != "all" and owner_sub["effective_plan"] != plan_f:
            continue

        rows.append({
            "id": wid,
            "website_url": site.get("url", ""),
            "website_name": site.get("name", ""),
            "website_owner": owner_name,
            "owner_email": owner_email,
            "company": owner_company,
            "owner_id": site.get("user_id", ""),
            "subscription_plan": owner_sub["effective_plan"],
            "registration_date": site.get("created_at"),
            "crawl_status": c_status,
            "pages_found": pages_found,
            "pages_crawled": pages_crawled,
            "seo_issues": seo_issues,
            "critical_issues": critical_issues,
            "warning_issues": warning_issues,
            "latest_score": rep.get("score"),
            "platform": (rep.get("technologies") or {}).get("primary_platform"),
            "module_score": (rep.get("optimization_modules") or {}).get("overall_score"),
            "modules_audited": len(((rep.get("optimization_modules") or {}).get("results") or {})),
        })

    total = len(rows)
    start = (page - 1) * limit
    return {
        "websites": rows[start : start + limit],
        "total": total,
        "page": page,
        "limit": limit,
    }


@router.get("/credits")
def admin_credits(limit: int = Query(default=100, ge=1, le=500)):
    """Credit Monitoring: platform totals, user-wise credit usage, and transaction ledger."""
    db = get_database()

    users = list(db.users.find({}).sort("credits.used", -1))
    total_issued = 0
    total_consumed = 0
    total_remaining = 0
    user_usage = []

    for u in users:
        cred = u.get("credits") or {"initial": 0, "used": 0, "remaining": 0}
        sub = evaluate_subscription(u)
        init_c = int(cred.get("initial", 0))
        used_c = int(cred.get("used", 0))
        rem_c = max(0, int(cred.get("remaining", 0)))
        total_issued += init_c
        total_consumed += used_c
        total_remaining += rem_c

        user_usage.append({
            "user_id": str(u["_id"]),
            "name": u.get("name", ""),
            "email": u.get("email", ""),
            "plan": sub["effective_plan"],
            "initial_credits": init_c,
            "used_credits": used_c,
            "remaining_credits": rem_c,
        })

    tx_docs = list(db.credit_transactions.find({}).sort("created_at", -1).limit(limit))

    return {
        "summary": {
            "total_credits_issued": total_issued,
            "total_credits_consumed": total_consumed,
            "remaining_credits": total_remaining,
        },
        "user_credit_usage": user_usage,
        "transactions": [serialize_credit_transaction(t) for t in tx_docs],
    }


@router.get("/ai-usage")
def admin_ai_usage(limit: int = Query(default=100, ge=1, le=500)):
    """AI Operation History and breakdown by operation name & source."""
    db = get_database()

    pipeline = [
        {"$match": {"transaction_type": "deduction"}},
        {
            "$group": {
                "_id": {"operation": "$operation_name", "source": "$source", "status": "$status"},
                "count": {"$sum": 1},
                "total_credits": {"$sum": "$credits_deducted"},
            }
        },
        {"$sort": {"count": -1}},
    ]
    breakdown = [
        {
            "operation_name": r["_id"].get("operation", ""),
            "source": r["_id"].get("source", "web"),
            "status": r["_id"].get("status", ""),
            "request_count": r["count"],
            "credits_consumed": r["total_credits"],
        }
        for r in db.credit_transactions.aggregate(pipeline)
    ]

    history_docs = list(
        db.credit_transactions.find({"transaction_type": "deduction"})
        .sort("created_at", -1)
        .limit(limit)
    )

    return {
        "breakdown": breakdown,
        "ai_operation_history": [serialize_credit_transaction(d) for d in history_docs],
    }


@router.get("/wordpress-connections")
def admin_wordpress_monitoring(limit: int = Query(default=100, ge=1, le=500)):
    """WordPress Plugin Monitoring: installations, free usage, connected accounts, Pro/Biz counts, API & AI calls."""
    db = get_database()

    connections = list(db.wordpress_connections.find({}).sort("updated_at", -1).limit(limit))
    install_site_ids = set(
        db.wordpress_usage.distinct("site_id", {"site_id": {"$nin": ["", None]}})
    )
    for c in connections:
        if c.get("site_id"):
            install_site_ids.add(c["site_id"])

    free_usage_count = db.wordpress_usage.count_documents({"mode": "free", "event_type": "free_analyze"})
    free_reports_count = db.wordpress_free_reports.count_documents({"mode": "free"})

    connected_list = [c for c in connections if c.get("status") == "connected"]
    pro_connections = sum(1 for c in connected_list if c.get("plan") == "professional")
    biz_connections = sum(1 for c in connected_list if c.get("plan") == "business")
    total_api_requests = sum(int(c.get("api_requests", 0)) for c in connections) + free_usage_count
    total_ai_requests = sum(int(c.get("ai_requests", 0)) for c in connections)

    serialized_connections = [
        {
            "id": str(c["_id"]),
            "user_id": c.get("user_id", ""),
            "user_email": c.get("user_email", ""),
            "site_url": c.get("site_url", ""),
            "site_domain": c.get("site_domain", ""),
            "site_name": c.get("site_name", ""),
            "plan": c.get("plan", ""),
            "status": c.get("status", "connected"),
            "wp_version": c.get("wp_version", ""),
            "plugin_version": c.get("plugin_version", ""),
            "api_requests": int(c.get("api_requests", 0)),
            "ai_requests": int(c.get("ai_requests", 0)),
            "connected_at": c.get("connected_at"),
            "last_seen_at": c.get("last_seen_at"),
        }
        for c in connections
    ]

    return {
        "summary": {
            "total_plugin_installations": len(install_site_ids),
            "free_plugin_usage": free_usage_count,
            "free_reports_generated": free_reports_count,
            "connected_accounts": len(connected_list),
            "professional_connections": pro_connections,
            "business_connections": biz_connections,
            "api_requests": total_api_requests,
            "ai_requests": total_ai_requests,
        },
        "connections": serialized_connections,
    }


@router.get("/logs")
def admin_system_logs(
    event_type: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
):
    """System Logs feed tracking login, registration, websites, audits, AI, credits, WP, and errors."""
    db = get_database()
    query: dict[str, Any] = {}

    if event_type and event_type.strip().lower() != "all":
        query["event_type"] = event_type.strip()
    if severity and severity.strip().lower() != "all":
        query["severity"] = severity.strip().lower()
    if search and search.strip():
        q = search.strip()
        query["$or"] = [
            {"message": {"$regex": q, "$options": "i"}},
            {"user_email": {"$regex": q, "$options": "i"}},
            {"event_type": {"$regex": q, "$options": "i"}},
        ]

    docs = list(db.system_logs.find(query).sort("created_at", -1).limit(limit))
    return {
        "logs": [serialize_log(d) for d in docs],
        "total": len(docs),
    }


# ===========================================================================
# Per-user detail & management actions
# ===========================================================================

class UpdateStatusRequest(BaseModel):
    status: str = Field(pattern="^(active|suspended)$")


class UpdatePlanRequest(BaseModel):
    plan: str = Field(pattern="^(basic|professional|business)$")
    billing_cycle: str = Field(default="monthly", pattern="^(monthly|annual|free)$")


class AdjustCreditsRequest(BaseModel):
    amount: int = Field(ge=-100000, le=100000)
    reason: str = Field(default="", max_length=300)


class UpdateRoleRequest(BaseModel):
    role: str = Field(pattern="^(user|super_admin)$")


class AdminCreateUserRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    plan: str = Field(default="basic", pattern="^(basic|professional|business)$")
    company: str = Field(default="", max_length=120)


class UpdateCompanyRequest(BaseModel):
    company: str = Field(default="", max_length=120)


def _user_oid(user_id: str) -> ObjectId:
    try:
        return ObjectId(user_id)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="Invalid user id")


def _get_user_or_404(db, user_id: str) -> dict:
    user = db.users.find_one({"_id": _user_oid(user_id)})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


def _forbid_self(current_admin: dict, user_id: str, action: str) -> None:
    if current_admin["id"] == user_id:
        raise HTTPException(status_code=400, detail=f"You cannot {action} your own account.")


def _admin_log(db, admin: dict, event: str, message: str, target: dict, metadata: dict | None = None):
    log_system_event(
        event,
        message,
        user_id=admin["id"],
        user_email=admin["email"],
        metadata={"target_user_id": str(target["_id"]), "target_email": target.get("email"), **(metadata or {})},
        db=db,
    )


def _user_summary(u: dict) -> dict[str, Any]:
    sub = evaluate_subscription(u)
    cred = u.get("credits") or {"initial": 0, "used": 0, "remaining": 0}
    return {
        "id": str(u["_id"]),
        "name": u.get("name", ""),
        "email": u.get("email", ""),
        "company": u.get("company", ""),
        "role": normalize_role(u.get("role")),
        "account_status": str(u.get("status") or "active").lower(),
        "email_verified": u.get("email_verified", True) is not False,
        "registration_date": u.get("created_at"),
        "last_login": u.get("last_login"),
        "subscription": sub,
        "credits": {
            "initial": int(cred.get("initial", 0)),
            "used": int(cred.get("used", 0)),
            "remaining": max(0, int(cred.get("remaining", 0))),
        },
    }


@router.get("/users/{user_id}")
def admin_user_detail(user_id: str):
    """Everything about one user: profile, websites (with latest score), reports, credits, activity."""
    db = get_database()
    user = _get_user_or_404(db, user_id)

    websites = list(db.websites.find({"user_id": user_id}).sort("created_at", -1))
    reports = list(db.reports.find({"user_id": user_id}).sort("created_at", -1).limit(200))

    reports_by_site: dict[str, list[dict]] = {}
    for r in reports:
        reports_by_site.setdefault(str(r.get("website_id")), []).append(r)

    website_rows = []
    for w in websites:
        wid = str(w["_id"])
        site_reports = reports_by_site.get(wid, [])
        latest = site_reports[0] if site_reports else None
        website_rows.append({
            "id": wid,
            "name": w.get("name", ""),
            "url": w.get("url", ""),
            "status": w.get("status", "active"),
            "created_at": w.get("created_at"),
            "total_reports": len(site_reports),
            "latest_score": latest.get("score") if latest else None,
            "latest_grade": latest.get("grade") if latest else None,
            "last_audit_at": latest.get("created_at") if latest else None,
            "module_score": ((latest or {}).get("optimization_modules") or {}).get("overall_score"),
            "module_scores": {
                mid: r.get("score")
                for mid, r in (((latest or {}).get("optimization_modules") or {}).get("results") or {}).items()
            },
        })

    site_names = {str(w["_id"]): w.get("name") or w.get("url", "") for w in websites}
    report_rows = [{
        "id": str(r["_id"]),
        "website_id": str(r.get("website_id")),
        "website_name": site_names.get(str(r.get("website_id")), "Deleted website"),
        "score": r.get("score"),
        "grade": r.get("grade"),
        "pages_scanned": r.get("pages_scanned", 0),
        "total_issues": (r.get("summary") or {}).get("total_issues", len(r.get("issues") or [])),
        "module_score": (r.get("optimization_modules") or {}).get("overall_score"),
        "modules": list(((r.get("optimization_modules") or {}).get("results") or {}).keys()),
        "created_at": r.get("created_at"),
    } for r in reports]

    transactions = [
        serialize_credit_transaction(t)
        for t in db.credit_transactions.find({"user_id": user_id}).sort("created_at", -1).limit(100)
    ]
    logs = [
        serialize_log(entry)
        for entry in db.system_logs.find(
            {"$or": [{"user_id": user_id}, {"metadata.target_user_id": user_id}]}
        ).sort("created_at", -1).limit(100)
    ]

    return {
        "user": _user_summary(user),
        "stats": {
            "total_websites": len(websites),
            "total_reports": db.reports.count_documents({"user_id": user_id}),
            "api_keys": db.api_keys.count_documents({"user_id": user_id}),
            "wordpress_sites": db.wordpress_connections.count_documents({"user_id": user_id}),
        },
        "websites": website_rows,
        "reports": report_rows,
        "credit_transactions": transactions,
        "activity": logs,
    }


@router.post("/users")
def admin_create_user(data: AdminCreateUserRequest, current_admin: dict = Depends(require_super_admin)):
    """Create a user with a password set by the admin (email is pre-verified)."""
    from app.routers.auth_routes import hash_password

    db = get_database()
    email = data.email.lower()
    if db.users.find_one({"email": email}):
        raise HTTPException(status_code=409, detail="Email already registered")
    enforce_password_policy(data.password)

    doc = create_user_document(
        name=data.name,
        email=email,
        password_hash=hash_password(data.password),
        role=ROLE_USER,
        email_verified=True,
        company=data.company,
    )
    doc["created_by_admin"] = current_admin["id"]
    res = db.users.insert_one(doc)
    doc["_id"] = res.inserted_id

    if data.plan != "basic":
        activate_subscription(db=db, user_id=str(res.inserted_id), target_plan=data.plan)

    _admin_log(db, current_admin, "admin_create_user", f"Admin created user {email}", doc, {"plan": data.plan})
    return {"message": "User created", "user": _user_summary(db.users.find_one({"_id": res.inserted_id}))}


@router.patch("/users/{user_id}/status")
def admin_update_status(user_id: str, data: UpdateStatusRequest, current_admin: dict = Depends(require_super_admin)):
    db = get_database()
    _forbid_self(current_admin, user_id, "change the status of")
    user = _get_user_or_404(db, user_id)
    db.users.update_one({"_id": user["_id"]}, {"$set": {"status": data.status}})
    _admin_log(db, current_admin, "admin_update_status", f"Admin set {user.get('email')} to {data.status}", user, {"status": data.status})
    return {"message": f"User is now {data.status}", "user": _user_summary(db.users.find_one({"_id": user["_id"]}))}


@router.patch("/users/{user_id}/plan")
def admin_update_plan(user_id: str, data: UpdatePlanRequest, current_admin: dict = Depends(require_super_admin)):
    db = get_database()
    user = _get_user_or_404(db, user_id)
    activate_subscription(db=db, user_id=user_id, target_plan=data.plan, billing_cycle=data.billing_cycle)
    _admin_log(db, current_admin, "admin_update_plan", f"Admin changed {user.get('email')} plan to {data.plan}", user, {"plan": data.plan})
    return {"message": f"Plan changed to {data.plan}", "user": _user_summary(db.users.find_one({"_id": user["_id"]}))}


@router.post("/users/{user_id}/credits")
def admin_adjust_credits(user_id: str, data: AdjustCreditsRequest, current_admin: dict = Depends(require_super_admin)):
    """Add (positive amount) or remove (negative amount) credits. Balance never goes below zero."""
    if data.amount == 0:
        raise HTTPException(status_code=400, detail="Amount must not be zero")

    db = get_database()
    user = _get_user_or_404(db, user_id)
    cred = user.get("credits") or {"initial": 0, "used": 0, "remaining": 0}
    before = max(0, int(cred.get("remaining", 0)))
    after = max(0, before + data.amount)
    change = after - before

    update: dict[str, Any] = {"$set": {"credits.remaining": after}}
    if change > 0:
        update["$inc"] = {"credits.initial": change}
    db.users.update_one({"_id": user["_id"]}, update)

    db.credit_transactions.insert_one({
        "user_id": user_id,
        "user_email": user.get("email", ""),
        "operation_name": "admin_adjustment",
        "transaction_type": "credit_grant" if change > 0 else "admin_deduction",
        "credits_before": before,
        "credits_deducted": max(0, -change),
        "credits_added": max(0, change),
        "credits_after": after,
        "status": "completed",
        "source": "admin",
        "metadata": {"reason": data.reason, "admin_id": current_admin["id"], "admin_email": current_admin["email"]},
        "created_at": datetime.now(timezone.utc),
    })
    _admin_log(db, current_admin, "admin_adjust_credits", f"Admin adjusted {user.get('email')} credits by {change}", user, {"change": change, "reason": data.reason})
    verb = "added" if change >= 0 else "removed"
    return {"message": f"Credits {verb}: {abs(change)}", "user": _user_summary(db.users.find_one({"_id": user["_id"]}))}


class AdminSetEmailRequest(BaseModel):
    email: EmailStr
    notify: bool = True


class AdminSetPasswordRequest(BaseModel):
    password: str = Field(min_length=8, max_length=72)
    notify: bool = True


def _notify_change(user: dict, what: str, notify: bool) -> bool:
    if not notify:
        return False
    try:
        from app.services.email_service import send_account_change_email

        return send_account_change_email(user.get("email", ""), user.get("name", ""), what)
    except Exception:
        return False


@router.patch("/users/{user_id}/email")
def admin_set_user_email(user_id: str, data: AdminSetEmailRequest, current_admin: dict = Depends(require_super_admin)):
    """Fix a customer's login email (e.g. a typo at sign-up). Use My Account for your own email."""
    _forbid_self(current_admin, user_id, "change the email of (use My Account)")
    db = get_database()
    user = _get_user_or_404(db, user_id)
    new_email = data.email.strip().lower()
    old_email = user.get("email", "")
    if new_email == old_email:
        raise HTTPException(status_code=400, detail="That is already this user's email")
    if db.users.find_one({"email": new_email}):
        raise HTTPException(status_code=409, detail="Another account already uses this email")
    db.users.update_one({"_id": user["_id"]}, {"$set": {"email": new_email, "email_verified": True,
                                                        "email_changed_at": datetime.now(timezone.utc)}})
    db.pending_registrations.delete_many({"email": new_email})
    db.email_otps.delete_many({"email": old_email})
    db.password_resets.delete_many({"email": old_email})
    updated = db.users.find_one({"_id": user["_id"]})
    sent = _notify_change(updated, f"login email (it is now {new_email})", data.notify)
    _admin_log(db, current_admin, "admin_set_email", f"Admin changed login email {old_email} -> {new_email}", user,
               {"old_email": old_email, "new_email": new_email, "notified": sent})
    return {"message": f"Login email changed to {new_email}" + (" · user notified" if sent else ""),
            "user": _user_summary(updated)}


@router.post("/users/{user_id}/password")
def admin_set_user_password(user_id: str, data: AdminSetPasswordRequest, current_admin: dict = Depends(require_super_admin)):
    """Set a new password for a customer who is locked out. Use My Account for your own password."""
    _forbid_self(current_admin, user_id, "set the password of (use My Account)")
    enforce_password_policy(data.password)
    db = get_database()
    user = _get_user_or_404(db, user_id)
    from app.routers.auth_routes import hash_password

    db.users.update_one({"_id": user["_id"]}, {"$set": {"password_hash": hash_password(data.password),
                                                        "password_changed_at": datetime.now(timezone.utc)}})
    db.password_resets.delete_many({"email": user.get("email", "")})
    sent = _notify_change(user, "password", data.notify)
    _admin_log(db, current_admin, "admin_set_password", f"Admin set a new password for {user.get('email')}", user,
               {"notified": sent})  # the password itself is never logged
    return {"message": "New password set" + (" · user notified" if sent else ""), "user": _user_summary(user)}


@router.patch("/users/{user_id}/role")
def admin_update_role(user_id: str, data: UpdateRoleRequest, current_admin: dict = Depends(require_super_admin)):
    db = get_database()
    _forbid_self(current_admin, user_id, "change the role of")
    user = _get_user_or_404(db, user_id)
    db.users.update_one({"_id": user["_id"]}, {"$set": {"role": data.role}})
    _admin_log(db, current_admin, "admin_update_role", f"Admin set {user.get('email')} role to {data.role}", user, {"role": data.role})
    return {"message": f"Role changed to {data.role}", "user": _user_summary(db.users.find_one({"_id": user["_id"]}))}


@router.post("/users/{user_id}/verify-email")
def admin_verify_email(user_id: str, current_admin: dict = Depends(require_super_admin)):
    db = get_database()
    user = _get_user_or_404(db, user_id)
    db.users.update_one(
        {"_id": user["_id"]},
        {"$set": {"email_verified": True, "email_verified_at": datetime.now(timezone.utc)}},
    )
    db.email_otps.delete_many({"email": user.get("email", "")})
    _admin_log(db, current_admin, "admin_verify_email", f"Admin verified email of {user.get('email')}", user)
    return {"message": "Email marked as verified", "user": _user_summary(db.users.find_one({"_id": user["_id"]}))}


@router.delete("/users/{user_id}")
def admin_delete_user(user_id: str, current_admin: dict = Depends(require_super_admin)):
    """Delete a user and their websites, reports, crawls, fixes and API keys.
    Credit transactions and system logs are kept for the audit trail."""
    db = get_database()
    _forbid_self(current_admin, user_id, "delete")
    user = _get_user_or_404(db, user_id)

    website_ids = [str(w["_id"]) for w in db.websites.find({"user_id": user_id}, {"_id": 1})]
    deleted = {
        "websites": db.websites.delete_many({"user_id": user_id}).deleted_count,
        "reports": db.reports.delete_many({"user_id": user_id}).deleted_count,
        "report_pages": db.report_pages.delete_many(
            {"$or": [{"user_id": user_id}, {"website_id": {"$in": website_ids}}]}
        ).deleted_count,
        "report_shares": db.report_shares.delete_many({"user_id": user_id}).deleted_count,
        "crawl_jobs": db.crawl_jobs.delete_many({"user_id": user_id}).deleted_count,
        "offpage_reports": db.offpage_reports.delete_many({"user_id": user_id}).deleted_count,
        "fixes": db.fixes.delete_many({"website_id": {"$in": website_ids}}).deleted_count,
        "saved_report_files": delete_archives(db, {"user_id": user_id}),
        "api_keys": db.api_keys.delete_many({"user_id": user_id}).deleted_count,
        "wordpress_connections": db.wordpress_connections.delete_many({"user_id": user_id}).deleted_count,
        **delete_insights(db, user_id),
    }
    db.email_otps.delete_many({"email": user.get("email", "")})
    db.users.delete_one({"_id": user["_id"]})

    _admin_log(db, current_admin, "admin_delete_user", f"Admin deleted user {user.get('email')}", user, {"deleted": deleted})
    return {"message": "User deleted", "deleted": deleted}


# ===========================================================================
# Registrations, companies & website drill-down
# ===========================================================================

NO_COMPANY = "No company"


def _company_key(name: str | None) -> str:
    return " ".join(str(name or "").split()).lower()


def _as_aware(dt):
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _latest_reports_by_site(db) -> dict[str, dict]:
    latest: dict[str, dict] = {}
    for rep in db.reports.find({}, {"website_id": 1, "score": 1, "grade": 1, "created_at": 1}).sort("created_at", -1):
        wid = str(rep.get("website_id") or "")
        if wid and wid not in latest:
            latest[wid] = rep
    return latest


@router.get("/registrations")
def admin_registration_stats(days: int = Query(default=30, ge=7, le=365)):
    """How many people registered: totals, recent sign-ups, daily trend, and how many added websites."""
    db = get_database()
    now = datetime.now(timezone.utc)
    start = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)

    users = list(db.users.find({}, {"created_at": 1, "company": 1}))
    site_owner_ids = set(db.websites.distinct("user_id"))

    by_day = {(start + timedelta(days=i)).strftime("%Y-%m-%d"): 0 for i in range(days)}
    last_7 = last_30 = today = 0
    for u in users:
        created = _as_aware(u.get("created_at"))
        if not created:
            continue
        age = now - created
        if age <= timedelta(days=7):
            last_7 += 1
        if age <= timedelta(days=30):
            last_30 += 1
        if created.date() == now.date():
            today += 1
        key = created.strftime("%Y-%m-%d")
        if key in by_day:
            by_day[key] += 1

    companies = {_company_key(u.get("company")) for u in users if _company_key(u.get("company"))}
    with_sites = sum(1 for u in users if str(u["_id"]) in site_owner_ids)

    return {
        "total_registered": len(users),
        "registered_today": today,
        "registered_last_7_days": last_7,
        "registered_last_30_days": last_30,
        "users_with_websites": with_sites,
        "users_without_websites": len(users) - with_sites,
        "total_companies": len(companies),
        "pending_registrations": db.pending_registrations.count_documents({}),
        "by_day": [{"date": d, "count": c} for d, c in by_day.items()],
    }


@router.get("/companies")
def admin_companies(
    search: str | None = Query(default=None),
    plan: str | None = Query(default=None),
):
    """Group every account by company with its members, plans and websites (any plan)."""
    db = get_database()
    latest = _latest_reports_by_site(db)
    report_counts = {
        str(row["_id"]): row["count"]
        for row in db.reports.aggregate([{"$group": {"_id": "$website_id", "count": {"$sum": 1}}}])
    }

    sites_by_user: dict[str, list[dict]] = {}
    for w in db.websites.find({}).sort("created_at", -1):
        sites_by_user.setdefault(str(w.get("user_id")), []).append(w)

    plan_f = (plan or "").strip().lower()
    q = (search or "").strip().lower()
    groups: dict[str, dict[str, Any]] = {}

    for u in db.users.find({}).sort("created_at", 1):
        uid = str(u["_id"])
        sub = evaluate_subscription(u)
        if plan_f and plan_f != "all" and sub["effective_plan"] != plan_f:
            continue

        raw = " ".join(str(u.get("company") or "").split())
        key = _company_key(raw) or "__none__"
        g = groups.setdefault(key, {
            "company": raw or NO_COMPANY,
            "has_company": bool(raw),
            "members": [],
            "websites": [],
            "plans": {},
        })

        g["members"].append({
            "id": uid,
            "name": u.get("name", ""),
            "email": u.get("email", ""),
            "role": normalize_role(u.get("role")),
            "plan": sub["effective_plan"],
            "status": str(u.get("status") or "active").lower(),
            "registered": u.get("created_at"),
        })
        g["plans"][sub["effective_plan"]] = g["plans"].get(sub["effective_plan"], 0) + 1

        for w in sites_by_user.get(uid, []):
            wid = str(w["_id"])
            rep = latest.get(wid) or {}
            g["websites"].append({
                "id": wid,
                "name": w.get("name", ""),
                "url": w.get("url", ""),
                "owner_id": uid,
                "owner_name": u.get("name", ""),
                "owner_plan": sub["effective_plan"],
                "created_at": w.get("created_at"),
                "total_reports": report_counts.get(wid, 0),
                "latest_score": rep.get("score"),
                "latest_grade": rep.get("grade"),
                "last_audit_at": rep.get("created_at"),
            })

    rows = []
    for g in groups.values():
        if q:
            hay = [g["company"]] + [m["name"] for m in g["members"]] + [m["email"] for m in g["members"]] + [w["url"] for w in g["websites"]]
            if not any(q in str(v).lower() for v in hay):
                continue
        scores = [w["latest_score"] for w in g["websites"] if isinstance(w["latest_score"], (int, float))]
        rows.append({
            **g,
            "total_members": len(g["members"]),
            "total_websites": len(g["websites"]),
            "total_reports": sum(w["total_reports"] for w in g["websites"]),
            "avg_score": round(sum(scores) / len(scores)) if scores else None,
        })

    # Named companies first (most websites first), "No company" last
    rows.sort(key=lambda r: (not r["has_company"], -r["total_websites"], r["company"].lower()))
    return {"companies": rows, "total": len(rows)}


@router.patch("/users/{user_id}/company")
def admin_update_company(user_id: str, data: UpdateCompanyRequest, current_admin: dict = Depends(require_super_admin)):
    db = get_database()
    user = _get_user_or_404(db, user_id)
    company = " ".join(data.company.split())
    db.users.update_one({"_id": user["_id"]}, {"$set": {"company": company}})
    _admin_log(db, current_admin, "admin_update_company", f"Admin set {user.get('email')} company to '{company}'", user, {"company": company})
    return {"message": "Company updated", "user": _user_summary(db.users.find_one({"_id": user["_id"]}))}


@router.post("/websites/{website_id}/technologies/scan")
def admin_scan_technologies(website_id: str, current_admin: dict = Depends(require_super_admin)):
    """Check a customer's website technology again and save it on their latest audit."""
    db = get_database()
    try:
        site = db.websites.find_one({"_id": ObjectId(website_id)})
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="Invalid website id")
    if not site:
        raise HTTPException(status_code=404, detail="Website not found")
    return rescan_technologies(db, site, current_admin)


@router.get("/websites/{website_id}")
def admin_website_detail(website_id: str):
    """Full details of any website (any plan): owner, company, latest audit, issues, report history, crawls."""
    db = get_database()
    try:
        site = db.websites.find_one({"_id": ObjectId(website_id)})
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="Invalid website id")
    if not site:
        raise HTTPException(status_code=404, detail="Website not found")

    owner = None
    try:
        owner = db.users.find_one({"_id": ObjectId(site.get("user_id"))})
    except (InvalidId, TypeError):
        pass

    reports = list(db.reports.find({"website_id": website_id}).sort("created_at", -1).limit(50))
    latest = reports[0] if reports else None

    latest_block = None
    if latest:
        issues = latest.get("issues") or []
        latest_block = {
            "id": str(latest["_id"]),
            "created_at": latest.get("created_at"),
            "score": latest.get("score"),
            "grade": latest.get("grade"),
            "pages_scanned": latest.get("pages_scanned") or latest.get("total_pages_crawled") or 0,
            "category_scores": latest.get("category_scores") or {},
            "summary": latest.get("summary") or {},
            "metrics": latest.get("report_metrics") or {},
            "technologies": latest.get("technologies") or {},
            "optimization_modules": latest.get("optimization_modules") or {},
            "issues": [
                {
                    "title": i.get("title", ""),
                    "severity": i.get("severity", ""),
                    "category": i.get("category", ""),
                    "affected_count": i.get("affected_count", 0),
                    "suggested_fix": i.get("suggested_fix") or i.get("recommendation", ""),
                }
                for i in issues[:100]
            ],
            "total_issues": len(issues),
        }

    history = [
        {
            "id": str(r["_id"]),
            "created_at": r.get("created_at"),
            "score": r.get("score"),
            "grade": r.get("grade"),
            "pages_scanned": r.get("pages_scanned") or r.get("total_pages_crawled") or 0,
            "total_issues": (r.get("summary") or {}).get("total_issues", len(r.get("issues") or [])),
        }
        for r in reports
    ]

    crawls = [
        {
            "id": str(j["_id"]),
            "status": j.get("status"),
            "started_at": j.get("started_at") or j.get("created_at"),
            "finished_at": j.get("finished_at") or j.get("completed_at"),
            "crawled_urls": j.get("crawled_urls", 0),
            "failed_urls": j.get("failed_urls", 0),
            "error": j.get("error", ""),
        }
        for j in db.crawl_jobs.find({"website_id": website_id}).sort("created_at", -1).limit(20)
    ]

    return {
        "website": {
            "id": website_id,
            "name": site.get("name", ""),
            "url": site.get("url", ""),
            "status": site.get("status", "active"),
            "created_at": site.get("created_at"),
        },
        "owner": _user_summary(owner) if owner else None,
        "latest_report": latest_block,
        "report_history": history,
        "crawl_jobs": crawls,
    }
