"""Razorpay checkout for paid plans.

1. ``start_checkout`` creates an order for the price of the plan *on the server*.
2. The browser opens Razorpay's window and sends back a signed payment id.
3. ``confirm_checkout`` checks the signature and the payment, then switches the plan.

The webhook does step 3 as well, for customers who close the browser right after paying.
A plan is switched once per order, whichever of the two arrives first.
"""

from __future__ import annotations

import hashlib
import hmac
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import HTTPException

from app.config.settings import settings
from app.database.ids import ObjectId, ReturnDocument
from app.services.activity_log_service import log_system_event
from app.services.subscription_service import activate_subscription, evaluate_subscription, get_plan_config
from app.utils.logger import logger

API = "https://api.razorpay.com/v1"


class PaymentRefused(HTTPException):
    """Razorpay answered, and said no. Other problems leave open whether it did something."""


def payments_ready() -> bool:
    return bool(settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET)


def _client() -> httpx.Client:
    return httpx.Client(base_url=API, auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET), timeout=20)


def _call(method: str, path: str, **kwargs) -> dict:
    try:
        with _client() as client:
            response = client.request(method, f"{API}{path}", **kwargs)
        body = response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "The payment service did not answer. Please try again")
    if response.status_code >= 400:
        reason = (body.get("error") or {}).get("description") if isinstance(body, dict) else ""
        certain = response.status_code < 500 and response.status_code not in (408, 409, 429)
        raise (PaymentRefused if certain else HTTPException)(502, f"The payment service refused: {reason or response.status_code}")
    return body


def price_of(plan_id: str, cycle: str) -> int:
    """Price in the smallest unit (paise or cents). Annual prices are per month, paid for a year."""
    plan = get_plan_config(plan_id)
    amount = plan["price_annual"] * 12 if cycle == "annual" else plan["price_monthly"]
    return int(round(float(amount) * 100))


def start_checkout(db, user: dict, plan_id: str, cycle: str) -> dict:
    if not payments_ready():
        raise HTTPException(503, "Online payment is not set up yet. Please contact support")
    amount = price_of(plan_id, cycle)
    if amount < 100:
        raise HTTPException(400, "This plan has no price, so it cannot be bought")
    receipt = ObjectId()
    order = _call("POST", "/orders", json={
        "amount": amount, "currency": settings.CURRENCY, "receipt": str(receipt),
        "notes": {"plan": plan_id, "billing_cycle": cycle}})
    db.payments.insert_one({
        "_id": receipt, "user_id": user["id"], "user_email": user.get("email", ""), "order_id": order["id"],
        "plan": plan_id, "billing_cycle": cycle, "amount": amount, "currency": settings.CURRENCY,
        "status": "created", "payment_id": None, "created_at": datetime.now(timezone.utc),
        "test": str(settings.RAZORPAY_KEY_ID).startswith("rzp_test_"),
        "next_check_at": datetime.now(timezone.utc) + timedelta(minutes=3)})
    return {"key_id": settings.RAZORPAY_KEY_ID, "order_id": order["id"], "amount": amount, "currency": settings.CURRENCY,
            "plan_name": get_plan_config(plan_id)["name"], "name": user.get("name", ""), "email": user.get("email", "")}


def _signed(message: bytes, secret: str, signature: str) -> bool:
    expected = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    return bool(secret) and hmac.compare_digest(expected.encode(), str(signature or "").encode())


def _keep_days(db, order: dict, before: dict | None, result: dict) -> None:
    """Renewing the same plan early adds to the days that are left, instead of losing them."""
    now = datetime.now(timezone.utc)
    starts, ends = now, result["subscription"]["expires_at"]
    old = evaluate_subscription(before or {})
    if old["is_active"] and old["plan"] == order["plan"]:
        until = old["expires_at"]
        if until is None:
            ends = None  # a plan without an end date stays that way
        else:
            until = until if until.tzinfo else until.replace(tzinfo=timezone.utc)
            starts, ends = until, until + timedelta(days=365 if order["billing_cycle"] == "annual" else 30)
        db.users.update_one({"_id": ObjectId(order["user_id"])}, {"$set": {"subscription.expires_at": ends}})
        result["subscription"]["expires_at"] = ends
    db.payments.update_one({"_id": order["_id"]}, {"$set": {"period_start": starts, "period_end": ends}})


def _fulfil(db, order: dict, payment: dict) -> dict | None:
    """Switch the plan once. Returns None when this order was already handled."""
    if (payment.get("order_id") != order["order_id"] or payment.get("status") != "captured"
            or int(payment.get("amount") or 0) != order["amount"] or payment.get("currency") != order["currency"]):
        raise HTTPException(400, "The payment does not match the order")
    claimed = db.payments.find_one_and_update(
        {"_id": order["_id"], "status": "created"},
        {"$set": {"status": "paid", "payment_id": payment["id"], "paid_at": datetime.now(timezone.utc)}},
        return_document=ReturnDocument.AFTER)
    if not claimed:
        return None
    try:
        before = db.users.find_one({"_id": ObjectId(order["user_id"])})
        result = activate_subscription(db=db, user_id=order["user_id"], target_plan=order["plan"], billing_cycle=order["billing_cycle"])
    except Exception:
        db.payments.update_one({"_id": order["_id"]}, {"$set": {"status": "created"}})  # the webhook tries again
        raise
    log_system_event("payment_received", f"Payment received for the {order['plan']} plan", user_id=order["user_id"],
                     user_email=order.get("user_email"), metadata={
                         "order_id": order["order_id"], "payment_id": payment["id"], "amount": order["amount"],
                         "currency": order["currency"]}, db=db)
    try:
        from app.services.invoice_service import invoice_for

        _keep_days(db, order, before, result)
        db.payments.update_one({"_id": order["_id"]}, {"$set": {"attention": ""}})
        invoice_for(db, db.payments.find_one({"_id": order["_id"]}))
    except Exception:
        logger.exception("The plan is active, but the invoice was not made")  # made later by payment_followup
    return result


def _captured(payment_id: str, order: dict) -> dict:
    payment = _call("GET", f"/payments/{payment_id}")
    if payment.get("status") == "authorized" and payment.get("order_id") == order["order_id"]:
        payment = _call("POST", f"/payments/{payment_id}/capture", json={"amount": order["amount"], "currency": order["currency"]})
    return payment


def confirm_checkout(db, user: dict, order_id: str, payment_id: str, signature: str) -> dict | None:
    order = db.payments.find_one({"order_id": order_id, "user_id": user["id"]})
    if not order:
        raise HTTPException(404, "This order does not exist")
    if not _signed(f"{order_id}|{payment_id}".encode(), settings.RAZORPAY_KEY_SECRET, signature):
        raise HTTPException(400, "The payment could not be verified")
    if order["status"] == "paid":
        return None
    return _fulfil(db, order, _captured(payment_id, order))


def handle_webhook(db, body: bytes, signature: str, event: dict) -> None:
    if not _signed(body, settings.RAZORPAY_WEBHOOK_SECRET, signature):
        raise HTTPException(400, "Wrong signature")
    from app.services import payment_followup

    db.counters.update_one({"_id": "razorpay_webhook"}, {"$set": {"last_at": datetime.now(timezone.utc)}}, upsert=True)
    if event.get("event") != "payment.captured":
        payment_followup.handle_event(db, event)
        return
    payment = ((event.get("payload") or {}).get("payment") or {}).get("entity") or {}
    order = db.payments.find_one({"order_id": payment.get("order_id") or "-"})
    if order and order["status"] == "created":
        try:
            _fulfil(db, order, payment)
        except HTTPException as problem:
            payment_followup.flag(db, order, payment, problem)
            raise
