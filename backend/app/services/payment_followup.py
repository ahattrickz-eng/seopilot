"""What happens around a payment: orders that were paid but never confirmed, failed payments,
refunds, disputes and renewal reminders. A thread looks after the parts nobody clicks on.
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from html import escape

from fastapi import HTTPException

from app.config.settings import settings
from app.database.ids import DuplicateKeyError, InvalidId, ObjectId, ReturnDocument
from app.services import invoice_service, payment_service
from app.services.activity_log_service import log_system_event
from app.services.email_service import send_email, smtp_configured
from app.services.invoice_service import aware
from app.services.payment_service import PaymentRefused
from app.services.subscription_service import PAID_PLANS, activate_subscription, evaluate_subscription
from app.utils.logger import logger

FIRST_CHECK = timedelta(minutes=3)
LAST_CHECK = timedelta(days=3)
UNANSWERED = "The payment service did not answer. Press Refund again: the money is never returned twice"


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- #
# Orders that were never confirmed
# --------------------------------------------------------------------------- #
def check_order(db, order: dict) -> str:
    """Ask Razorpay what happened to an open order. Returns "paid" or "open"."""
    answer = payment_service._call("GET", f"/orders/{order['order_id']}/payments")
    for payment in answer.get("items") or []:
        if payment.get("status") in ("captured", "authorized"):
            try:
                if payment["status"] == "authorized":
                    payment = payment_service._captured(payment["id"], order)
                payment_service._fulfil(db, order, payment)
            except HTTPException as problem:
                if problem.status_code != 502:  # 502: no answer, so the next round tries again
                    flag(db, order, payment, problem)
                raise
            return "paid"
    return "open"


def flag(db, order: dict, payment: dict, problem: HTTPException) -> None:
    """The customer paid, but the plan could not be switched on. An admin has to look at it."""
    db.payments.update_one({"_id": order["_id"], "status": "created"}, {"$set": {
        "attention": f"Paid, but the plan is not switched on: {problem.detail}", "payment_id": payment.get("id"),
        "next_check_at": None}})
    log_system_event("payment_problem", f"Payment {payment.get('id')} needs a look: {problem.detail}", severity="error",
                     user_id=order["user_id"], user_email=order.get("user_email"), db=db)


def settle_open(db, moment: datetime | None = None) -> int:
    """Finish orders whose customer closed the browser when no webhook arrived."""
    if not payment_service.payments_ready():
        return 0
    moment, settled = moment or _now(), 0
    for order in list(db.payments.find({"status": "created"})):
        due = aware(order.get("next_check_at"))
        if not due or due > moment:
            continue
        age = moment - aware(order["created_at"])
        later = moment + max(age, FIRST_CHECK) if age < LAST_CHECK else None  # checks get rarer, then stop
        if not db.payments.find_one_and_update(
                {"_id": order["_id"], "status": "created", "next_check_at": order["next_check_at"]},
                {"$set": {"next_check_at": later}}):
            continue
        try:
            settled += check_order(db, order) == "paid"
        except HTTPException as problem:
            logger.warning("Could not check order %s: %s", order["order_id"], problem.detail)
    return settled


# --------------------------------------------------------------------------- #
# Refunds
# --------------------------------------------------------------------------- #
def _save_refund(db, payment: dict, entity: dict) -> dict:
    """Store what Razorpay says about a refund, wherever it was started. Safe to repeat."""
    request_id = (entity.get("notes") or {}).get("request_id") if isinstance(entity.get("notes"), dict) else None
    saved = db.refunds.find_one({"refund_id": entity["id"]})
    if not saved and request_id:
        saved = db.refunds.find_one({"_id": request_id, "payment": str(payment["_id"])})
    if not saved:  # started on Razorpay's own website
        try:
            db.refunds.update_one({"_id": entity["id"]}, {"$setOnInsert": {
                "payment": str(payment["_id"]), "amount": int(entity["amount"]), "reason": "Made on the Razorpay website",
                "status": "requested", "end_plan": False, "by": "", "created_at": _now()}}, upsert=True)
        except DuplicateKeyError:
            pass
        saved = db.refunds.find_one({"_id": entity["id"]})
    status = entity.get("status") if entity.get("status") in ("pending", "processed", "failed") else "pending"
    if saved["status"] == "processed" and status == "pending":
        status = "processed"  # messages can arrive in the wrong order
    changes = {"refund_id": entity["id"], "status": status, "error": ""}
    if status == "processed" and not saved.get("processed_at"):
        changes["processed_at"] = _now()
    db.refunds.update_one({"_id": saved["_id"]}, {"$set": changes})
    saved = {**saved, **changes}
    total = sum(r["amount"] for r in db.refunds.find({"payment": str(payment["_id"])}) if r["status"] in ("pending", "processed"))
    db.payments.update_one({"_id": payment["_id"]}, {"$set": {
        "refunded_amount": total, **({"attention": ""} if total >= payment["amount"] else {})}})

    if status != "failed" and db.refunds.find_one_and_update({"_id": saved["_id"], "end_plan": True}, {"$set": {"end_plan": False}}):
        try:
            activate_subscription(db=db, user_id=payment["user_id"], target_plan="basic", billing_cycle="free")
        except HTTPException:
            pass  # the account was deleted in the meantime
    if status == "processed":
        try:
            invoice_service.credit_note_for(db, payment, saved)
        except Exception:
            logger.exception("Credit note failed")  # the thread makes it later
    return saved


def sync_refunds(db, payment: dict) -> None:
    """Catch up with refunds made on Razorpay's website, or whose answer was lost."""
    answer = payment_service._call("GET", f"/payments/{payment['payment_id']}/refunds")
    for entity in answer.get("items") or []:
        _save_refund(db, payment, entity)


def _clear_unanswered(db, payment: dict) -> dict:
    """Find out what became of refunds without an answer, before starting another one."""
    def waiting():
        return list(db.refunds.find({"payment": str(payment["_id"]), "status": "requested"}))

    if not waiting():
        return payment
    sync_refunds(db, payment)
    for item in waiting():
        if aware(item["created_at"]) > _now() - timedelta(minutes=2):
            raise HTTPException(409, "Another refund for this payment is being handled. Try again in two minutes")
        db.refunds.update_one({"_id": item["_id"], "status": "requested"},
                              {"$set": {"status": "failed", "error": "It never reached Razorpay"}})
    return db.payments.find_one({"_id": payment["_id"]})


def refund(db, payment: dict, amount: int | None, reason: str, end_plan: bool, request_id: str, admin: dict) -> dict:
    if not payment.get("payment_id"):  # also set when the money came in but the plan could not start
        raise HTTPException(400, "Only a paid order can be refunded")
    saved = db.refunds.find_one({"_id": request_id})
    if saved and saved["payment"] != str(payment["_id"]):
        raise HTTPException(409, "This refund request belongs to another payment")
    if saved and saved["status"] != "requested":
        return saved  # pressed twice
    if not saved:
        payment = _clear_unanswered(db, payment)
        left = payment["amount"] - int(payment.get("refunded_amount") or 0)
        amount = left if amount is None else amount
        if left <= 0:
            raise HTTPException(400, "This payment is already fully refunded")
        if not 100 <= amount <= left:
            raise HTTPException(400, f"Choose an amount between {invoice_service.money(100, payment['currency'])} and "
                                     f"{invoice_service.money(left, payment['currency'])}")
        try:
            db.refunds.insert_one({"_id": request_id, "payment": str(payment["_id"]), "amount": amount, "reason": reason,
                                   "status": "requested", "end_plan": end_plan, "by": admin.get("email", ""), "created_at": _now()})
        except DuplicateKeyError:
            raise HTTPException(409, "This refund is already being handled")
        saved = db.refunds.find_one({"_id": request_id})
    try:  # the same id and the same content: Razorpay pays back once, however often this is repeated
        entity = payment_service._call(
            "POST", f"/payments/{payment['payment_id']}/refund", headers={"X-Refund-Idempotency": request_id},
            json={"amount": saved["amount"], "speed": "normal", "notes": {"request_id": request_id}})
    except PaymentRefused as problem:
        db.refunds.update_one({"_id": request_id}, {"$set": {"status": "failed", "error": str(problem.detail)}})
        raise
    except HTTPException:
        raise HTTPException(502, UNANSWERED)
    saved = _save_refund(db, payment, entity)
    log_system_event("payment_refunded", f"Refund of {invoice_service.money(saved['amount'], payment['currency'])} for "
                                         f"{payment.get('user_email')}",
                     user_id=admin.get("id"), user_email=admin.get("email"), db=db, metadata={
                         "order_id": payment["order_id"], "refund_id": saved["refund_id"], "reason": saved["reason"]})
    return saved


# --------------------------------------------------------------------------- #
# Webhook events other than a successful payment
# --------------------------------------------------------------------------- #
def handle_event(db, event: dict) -> None:
    """The signature was checked before. Unknown events are ignored."""
    kind = str(event.get("event") or "")
    payload = event.get("payload") or {}

    def entity(name: str) -> dict:
        return (payload.get(name) or {}).get("entity") or {}

    if kind == "payment.failed":
        # The order stays open: the customer may try another card in the same window
        failed = entity("payment")
        db.payments.update_one({"order_id": failed.get("order_id") or "-", "status": "created"}, {"$set": {
            "last_error": str(failed.get("error_description") or "The payment failed")[:300], "failed_at": _now()}})
    elif kind.startswith("refund."):
        item = entity("refund")
        payment = db.payments.find_one({"payment_id": item.get("payment_id") or "-"})
        if payment and item.get("id"):
            _save_refund(db, payment, item)
    elif kind.startswith("payment.dispute."):
        item = entity("dispute")
        step = kind.rsplit(".", 1)[1]
        payment = db.payments.find_one({"payment_id": item.get("payment_id") or entity("payment").get("id") or "-"})
        if payment:
            text = "" if step == "won" else f"Dispute with the customer's bank ({step.replace('_', ' ')}). Open Razorpay to answer it"
            db.payments.update_one({"_id": payment["_id"]}, {"$set": {"attention": text}})
            log_system_event("payment_dispute", f"Payment dispute: {step}", severity="warning", user_id=payment["user_id"],
                             user_email=payment.get("user_email"), metadata={"payment_id": payment["payment_id"]}, db=db)


# --------------------------------------------------------------------------- #
# Invoices that were missed, and reminders
# --------------------------------------------------------------------------- #
def missing_invoices(db) -> int:
    made = 0
    for payment in list(db.payments.find({"status": "paid"})):
        if not payment.get("invoice_id"):
            invoice_service.invoice_for(db, payment)
            made += 1
    for item in list(db.refunds.find({"status": "processed"})):
        if not db.invoices.find_one({"_id": f"cn_{item['_id']}"}):
            payment = db.payments.find_one({"_id": ObjectId(item["payment"])})
            if payment:
                invoice_service.credit_note_for(db, payment, item)
                made += 1
    return made


def _stage(left: timedelta) -> str:
    if left <= timedelta(days=-3) or left > timedelta(days=7):
        return ""
    return "ended" if left <= timedelta() else "1 day" if left <= timedelta(days=1) else "7 days"


def remind(db, moment: datetime | None = None) -> int:
    """One email a week before a bought plan ends, one the day before, and one when it ended."""
    if not (payment_service.payments_ready() and smtp_configured() and settings.PAYMENT_REMINDERS):
        return 0
    moment, sent = moment or _now(), 0
    for user in list(db.users.find({"subscription.plan": {"$in": sorted(PAID_PLANS)}})):
        sub = evaluate_subscription(user)
        ends = aware(sub["expires_at"])
        stage = _stage(ends - moment) if ends else ""
        mark = f"{ends.isoformat()} {stage}" if ends else ""
        if (not stage or user.get("billing_reminder") == mark or str(user.get("status") or "active").lower() != "active"
                or not db.payments.find_one({"user_id": str(user["_id"]), "status": "paid"})):
            continue
        if not db.users.find_one_and_update({"_id": user["_id"], "billing_reminder": user.get("billing_reminder")},
                                            {"$set": {"billing_reminder": mark}}):
            continue
        day = ends.astimezone(invoice_service.IST).strftime("%d %b %Y")
        link = f"{settings.FRONTEND_ORIGIN.rstrip('/')}/billing"
        what = f"Your {sub['plan_name']} plan {'ended' if stage == 'ended' else 'ends'} on {day}."
        tail = ("Renew it to use the AI tools again. Your data is still there." if stage == "ended" else
                "It is not renewed automatically. If you renew now, the days you have left are added to the new period.")
        name = user.get("name") or "there"
        try:
            send_email(user["email"], what.rstrip("."), f"Hi {name},\n\n{what} {tail}\n\nRenew: {link}",
                       f'<div style="font-family:Arial,sans-serif;max-width:520px;color:#1f2937"><p>Hi {escape(name)},</p>'
                       f'<p>{escape(what)} {escape(tail)}</p><p><a href="{escape(link)}">Renew your plan</a></p></div>')
            sent += 1
        except Exception as error:
            logger.warning("Renewal reminder failed: %s", type(error).__name__)
    return sent


_stop = threading.Event()


def start(get_db) -> None:
    _stop.clear()

    def loop():
        minute = 0
        while not _stop.wait(60):
            jobs = [settle_open, invoice_service.send_waiting]
            if minute % 10 == 0:
                jobs.insert(0, missing_invoices)
            if minute % 60 == 0:
                jobs.append(remind)
            minute += 1
            for job in jobs:
                try:
                    job(get_db())
                except Exception:
                    logger.exception("Payment background job failed")

    threading.Thread(target=loop, daemon=True, name="payment-followup").start()


def stop() -> None:
    _stop.set()


def get_payment(db, payment_id: str) -> dict:
    try:
        payment = db.payments.find_one({"_id": ObjectId(payment_id)})
    except (InvalidId, TypeError):
        payment = None
    if not payment:
        raise HTTPException(404, "This payment does not exist")
    return payment
