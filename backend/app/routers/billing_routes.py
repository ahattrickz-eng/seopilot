"""Payment history, invoices and billing details of a customer, and the payments page of the admin."""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from app.analytics.widgets import to_csv
from app.authentication.dependencies import get_current_user, require_super_admin
from app.config.settings import settings
from app.database.connection import get_database
from app.database.ids import ObjectId
from app.services import invoice_service, payment_followup
from app.services.activity_log_service import log_system_event
from app.services.email_service import smtp_configured
from app.services.invoice_service import IST, STATES, aware
from app.services.payment_service import payments_ready
from app.services.subscription_service import get_plan_config

router = APIRouter(prefix="/subscription", tags=["Billing"])
admin_router = APIRouter(prefix="/admin/payments", tags=["Super Admin: Payments"],
                         dependencies=[Depends(require_super_admin)])


def _status(p: dict) -> str:
    """One word for the screen. ``status`` in the database only knows created and paid."""
    refunded = int(p.get("refunded_amount") or 0)
    if refunded >= p["amount"]:
        return "refunded"
    if refunded:
        return "partly_refunded"
    if p["status"] == "paid":
        return "paid"
    return "failed" if p.get("last_error") else "open"


def _documents(db, payments: list[dict]) -> dict[str, list[dict]]:
    found: dict[str, list[dict]] = {}
    users = sorted({p["user_id"] for p in payments})
    for doc in db.invoices.find({"user_id": {"$in": users}}) if users else []:
        if doc.get("number"):
            found.setdefault(doc["payment"], []).append({
                "id": doc["_id"], "kind": doc["kind"], "number": doc["number"], "email_status": doc["email_status"]})
    return found


def _view(p: dict, documents: dict[str, list[dict]]) -> dict:
    return {"id": str(p["_id"]), "date": p.get("paid_at") or p["created_at"], "plan": p["plan"],
            "plan_name": get_plan_config(p["plan"])["name"], "billing_cycle": p["billing_cycle"], "amount": p["amount"],
            "currency": p["currency"], "refunded_amount": int(p.get("refunded_amount") or 0), "status": _status(p),
            "test": bool(p.get("test")), "period_start": p.get("period_start"), "period_end": p.get("period_end"),
            "last_error": p.get("last_error", "") if p["status"] != "paid" else "", "documents": documents.get(str(p["_id"]), [])}


def _page_of(doc: dict) -> dict:
    return {"id": doc["_id"], "number": doc["number"], "title": invoice_service.title_of(doc), "html": invoice_service.render(doc)}


# --------------------------------------------------------------------------- #
# Customer
# --------------------------------------------------------------------------- #
class BillingDetails(BaseModel):
    name: str = Field(default="", max_length=120)
    gstin: str = Field(default="", max_length=20)
    address: str = Field(default="", max_length=300)
    city: str = Field(default="", max_length=80)
    pincode: str = Field(default="", max_length=12)
    state: str = Field(default="", max_length=60)
    country: str = Field(default="India", max_length=60)


@router.get("/payments")
def my_payments(user: dict = Depends(get_current_user)):
    """Payments that went through or failed. Windows closed without paying are left out."""
    db = get_database()
    mine = [p for p in db.payments.find({"user_id": user["id"]}).sort("created_at", -1) if _status(p) != "open"][:100]
    documents = _documents(db, mine)
    return {"payments": [_view(p, documents) for p in mine]}


@router.get("/invoices/{invoice_id}")
def my_invoice(invoice_id: str, user: dict = Depends(get_current_user)):
    return _page_of(invoice_service.open_invoice(get_database(), invoice_id, user["id"]))


@router.get("/billing-details")
def my_billing_details(user: dict = Depends(get_current_user)):
    saved = get_database().users.find_one({"_id": ObjectId(user["id"])}) or {}
    return {"details": {**BillingDetails().model_dump(), **(saved.get("billing_details") or {})}, "states": sorted(STATES.values())}


@router.put("/billing-details")
def save_billing_details(data: BillingDetails, user: dict = Depends(get_current_user)):
    details = {key: " ".join(value.split()) for key, value in data.model_dump().items()}
    details["country"] = details["country"] or "India"
    details["gstin"] = details["gstin"].replace(" ", "").upper()
    if details["country"].lower() == "india":
        details["country"] = "India"
        if details["state"] and details["state"] not in STATES.values():
            raise HTTPException(422, "Choose a state from the list")
        if details["gstin"]:
            if not invoice_service.valid_gstin(details["gstin"]):
                raise HTTPException(422, "This GSTIN is not right. Check the 15 characters")
            state = STATES[details["gstin"][:2]]
            if details["state"] and details["state"] != state:
                raise HTTPException(422, f"This GSTIN belongs to {state}, not {details['state']}")
            details["state"] = state
    elif details["gstin"]:
        raise HTTPException(422, "A GSTIN is only for customers in India")
    get_database().users.update_one({"_id": ObjectId(user["id"])}, {"$set": {"billing_details": details}})
    return {"message": "Billing details saved. They are used on your next invoices.", "details": details}


# --------------------------------------------------------------------------- #
# Admin
# --------------------------------------------------------------------------- #
class RefundRequest(BaseModel):
    amount: int | None = Field(default=None, ge=1, description="Paise or cents. Empty: everything that is left")
    reason: str = Field(default="", max_length=300)
    end_plan: bool = False
    request_id: str = Field(pattern=r"^[A-Za-z0-9-]{16,64}$")


@admin_router.get("")
def list_payments(
    status: Literal["all", "paid", "refunded", "failed", "open", "attention"] = "all",
    search: str = Query(default="", max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
):
    db = get_database()
    month = datetime.now(IST).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    wanted, totals, rows, attention = search.strip().lower(), {}, [], 0
    for p in db.payments.find({}).sort("created_at", -1):
        state = _status(p)
        attention += bool(p.get("attention"))
        if p["status"] == "paid":
            t = totals.setdefault((bool(p.get("test")), p["currency"]), {
                "test": bool(p.get("test")), "currency": p["currency"], "count": 0, "received": 0, "refunded": 0, "this_month": 0})
            t["count"] += 1
            t["received"] += p["amount"]
            t["refunded"] += int(p.get("refunded_amount") or 0)
            t["this_month"] += p["amount"] if aware(p["paid_at"]) >= month else 0
        shown = (status == "all" or (status == "attention" and p.get("attention")) or state == status
                 or (status == "refunded" and state == "partly_refunded"))
        if shown and (not wanted or any(wanted in str(p.get(k) or "").lower() for k in ("user_email", "order_id", "payment_id"))):
            rows.append(p)
    part = rows[(page - 1) * page_size:page * page_size]
    documents = _documents(db, part)
    payments = []
    for p in part:
        refunds = [{"id": str(r["_id"]), "amount": r["amount"], "status": r["status"], "reason": r["reason"], "by": r["by"],
                    "error": r.get("error", ""), "date": r["created_at"]} for r in db.refunds.find({"payment": str(p["_id"])})]
        payments.append({**_view(p, documents), "user_id": p["user_id"], "user_email": p.get("user_email", ""),
                         "order_id": p["order_id"], "payment_id": p.get("payment_id"), "attention": p.get("attention", ""),
                         "refunds": refunds})
    return {"payments": payments, "total": len(rows), "page": page, "page_size": page_size, "attention": attention,
            "totals": sorted(totals.values(), key=lambda t: (t["test"], t["currency"]))}


@admin_router.get("/setup")
def payment_setup():
    """What is ready and what is still missing, in the order it has to be done."""
    key, gstin = str(settings.RAZORPAY_KEY_ID or ""), str(settings.COMPANY_GSTIN or "").strip().upper()
    test, live_server = key.startswith("rzp_test_"), str(settings.ENVIRONMENT).lower() != "development"
    last = (get_database().counters.find_one({"_id": "razorpay_webhook"}) or {}).get("last_at")
    steps = []

    def step(name: str, ok: bool, text: str, needed: bool = True):
        steps.append({"name": name, "ok": ok, "text": text, "needed": needed})

    step("Razorpay keys", payments_ready(), "Key ID and key secret are saved." if payments_ready() else
         "Add the key ID and key secret from Razorpay. Until then customers cannot pay.")
    if payments_ready():
        same = key.startswith(f"rzp_{settings.RAZORPAY_MODE}_")
        step("Mode", same and not (test and live_server),
             f"The keys are {'test' if test else 'live'} keys, but the mode says {settings.RAZORPAY_MODE}. Make them the same." if not same else
             "These are test keys on a public server: anyone can get a paid plan with a test card. Use live keys." if test and live_server else
             "Test keys: you can try everything, no real money moves." if test else "Live keys: customers pay real money.")
    step("Webhook secret", bool(settings.RAZORPAY_WEBHOOK_SECRET), "The webhook secret is saved." if settings.RAZORPAY_WEBHOOK_SECRET else
         "Add a webhook in Razorpay with the address below, and save its secret here.")
    step("Webhook messages", bool(last), f"Last message: {aware(last).astimezone(IST):%d %b %Y, %H:%M} (Indian time)." if last else
         "No message from Razorpay yet. Payments still work: open orders are also checked every few minutes.", needed=False)
    filled = bool(settings.COMPANY_NAME and settings.COMPANY_ADDRESS and invoice_service.seller()["state"])
    step("Company details", filled, "Name, address and state are printed on invoices." if filled else
         "Add your legal name, address and state. They are printed on every invoice.")
    step("GST", invoice_service.valid_gstin(gstin), "Invoices show GST." if invoice_service.valid_gstin(gstin) else
         "This GSTIN is not right. Check the 15 characters." if gstin else
         "No GSTIN, so invoices show no GST. That is fine if your business is not registered.", needed=bool(gstin))
    prices = ", ".join(f"{plan['name']} {invoice_service.money(int(plan['price_monthly'] * 100), settings.CURRENCY)} a month"
                       for plan in (get_plan_config("professional"), get_plan_config("business")))
    step("Prices", settings.CURRENCY == "INR", f"You charge: {prices}. Check that this is what you want." if settings.CURRENCY == "INR" else
         f"You charge: {prices}. For {settings.CURRENCY}, Razorpay has to switch on international payments for your account. "
         "For customers in India choose INR, and then change the plan prices too.", needed=False)
    step("Email", smtp_configured(), "Invoices and reminders are emailed." if smtp_configured() else
         "Email is not set up, so invoices can only be opened on the Billing page.")
    return {"steps": steps, "ready": all(s["ok"] for s in steps if s["needed"]), "webhook_path": f"{settings.API_PREFIX}/subscription/webhook",
            "webhook_events": ["payment.captured", "payment.failed", "refund.created", "refund.processed", "refund.failed",
                               "payment.dispute.created", "payment.dispute.won", "payment.dispute.lost"]}


@admin_router.get("/export")
def export_invoices(start: date, end: date):
    """Invoices and credit notes of a period (Indian time) for the accountant. Test payments are left out."""
    first = datetime.combine(start, time(), IST)
    last = datetime.combine(end, time(), IST) + timedelta(days=1)
    rows = []
    for doc in get_database().invoices.find({}).sort("date", 1):
        if not doc.get("number") or doc["test"] or not first <= aware(doc["date"]) < last:
            continue
        sign = -1 if doc["kind"] == "credit_note" else 1
        rows.append([invoice_service.title_of(doc), doc["number"], aware(doc["date"]).astimezone(IST).strftime("%Y-%m-%d"),
                     (doc.get("original") or {}).get("number", ""), doc["buyer"]["name"], doc["buyer"]["email"], doc["buyer"]["gstin"],
                     doc["place"], doc["sac"], doc["currency"], *(sign * doc[k] / 100 for k in ("taxable", "cgst", "sgst", "igst", "amount")),
                     doc["rate"], doc.get("razorpay_id") or ""])
    header = ["Type", "Number", "Date", "For invoice", "Customer", "Email", "GSTIN", "Place of supply", "SAC", "Currency",
              "Taxable value", "CGST", "SGST/UTGST", "IGST", "Total", "GST rate %", "Payment ID"]
    return Response(to_csv(header, rows), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="invoices-{start}-{end}.csv"'})


@admin_router.get("/invoices/{invoice_id}")
def admin_invoice(invoice_id: str):
    return _page_of(invoice_service.open_invoice(get_database(), invoice_id))


@admin_router.post("/invoices/{invoice_id}/email")
def email_invoice(invoice_id: str, admin: dict = Depends(require_super_admin)):
    db = get_database()
    doc = invoice_service.open_invoice(db, invoice_id)
    if not smtp_configured():
        raise HTTPException(400, "Email is not set up. Add it in Settings")
    try:
        invoice_service.send(doc)
    except Exception:
        raise HTTPException(502, "The mail server did not take the email. Check the email settings")
    db.invoices.update_one({"_id": invoice_id}, {"$set": {"email_status": "sent", "emailed_at": datetime.now(timezone.utc)}})
    log_system_event("invoice_emailed", f"Invoice {doc['number']} sent again", user_id=admin["id"], user_email=admin["email"], db=db)
    return {"message": f"Sent to {doc['buyer']['email']}"}


@admin_router.post("/{payment_id}/check")
def check_payment(payment_id: str):
    """Ask Razorpay now, instead of waiting for the webhook."""
    db = get_database()
    payment = payment_followup.get_payment(db, payment_id)
    if payment.get("payment_id") and (payment["status"] == "paid" or payment.get("refunded_amount")):
        payment_followup.sync_refunds(db, payment)
        return {"message": "Up to date with Razorpay."}
    if payment_followup.check_order(db, payment) == "paid":
        return {"message": "This order was paid. The plan is active now."}
    return {"message": "Razorpay has no successful payment for this order."}


@admin_router.post("/{payment_id}/refund")
def refund_payment(payment_id: str, data: RefundRequest, admin: dict = Depends(require_super_admin)):
    db = get_database()
    payment = payment_followup.get_payment(db, payment_id)
    done = payment_followup.refund(db, payment, data.amount, re.sub(r"\s+", " ", data.reason).strip(), data.end_plan, data.request_id, admin)
    amount = invoice_service.money(done["amount"], payment["currency"])
    if done["status"] == "failed":
        raise HTTPException(400, f"The refund of {amount} failed: {done.get('error') or 'Razorpay could not pay it back'}")
    return {"message": f"{amount} refunded." if done["status"] == "processed" else f"Refund of {amount} started. The bank may need some days."}
