"""GST invoices for plan payments, and credit notes for refunds.

Prices already include GST, so the customer never pays more than the price they saw: the tax is
worked out backwards from the amount paid. An invoice is a snapshot. Changing the company or the
customer details later never changes an invoice that was already issued.
"""

from __future__ import annotations

import re
import threading
from datetime import datetime, timedelta, timezone
from html import escape

from fastapi import HTTPException

from app.config.settings import settings
from app.database.ids import DuplicateKeyError, InvalidId, ObjectId, ReturnDocument
from app.services.email_service import send_email, smtp_configured
from app.services.subscription_service import get_plan_config
from app.utils.logger import logger

IST = timezone(timedelta(hours=5, minutes=30))
EMAIL_TRIES = 5
SYMBOLS = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}

STATES = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand",
    "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
    "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura", "17": "Meghalaya",
    "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh",
    "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra", "29": "Karnataka",
    "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry",
    "35": "Andaman and Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
}
GSTIN = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def aware(value: datetime | None) -> datetime | None:
    return value if value is None or value.tzinfo else value.replace(tzinfo=timezone.utc)


def valid_gstin(value: str) -> bool:
    """Shape, state and check digit, so a typing mistake is caught."""
    if not GSTIN.match(value or "") or value[:2] not in STATES:
        return False
    total = 0
    for position, letter in enumerate(value[:14]):
        product = _DIGITS.index(letter) * (position % 2 + 1)
        total += product // 36 + product % 36
    return _DIGITS[(36 - total % 36) % 36] == value[14]


def state_code(name: str) -> str:
    wanted = re.sub(r"[^a-z]", "", str(name or "").lower().replace("&", "and"))
    return next((code for code, state in STATES.items() if re.sub(r"[^a-z]", "", state.lower()) == wanted), "")


def money(amount: int, currency: str) -> str:
    """123456789 paise -> ₹12,34,567.89"""
    whole, cents = divmod(abs(int(amount)), 100)
    digits = str(whole)
    if currency == "INR" and len(digits) > 3:
        digits = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", digits[:-3]) + "," + digits[-3:]
    else:
        digits = f"{whole:,}"
    return f"{SYMBOLS.get(currency, currency + ' ')}{digits}.{cents:02d}"


# --------------------------------------------------------------------------- #
# Who sells, who buys, how much tax
# --------------------------------------------------------------------------- #
def seller() -> dict:
    gstin = str(settings.COMPANY_GSTIN or "").strip().upper()
    code = gstin[:2] if gstin[:2] in STATES else state_code(settings.COMPANY_STATE)
    return {"name": settings.COMPANY_NAME or settings.SMTP_FROM_NAME or "SEO Pilot", "gstin": gstin,
            "address": settings.COMPANY_ADDRESS, "state": STATES.get(code, settings.COMPANY_STATE), "state_code": code,
            "email": settings.COMPANY_EMAIL, "phone": settings.COMPANY_PHONE, "lut": str(settings.COMPANY_LUT or "").strip()}


def buyer(db, payment: dict) -> dict:
    user = {}
    try:
        user = db.users.find_one({"_id": ObjectId(payment["user_id"])}) or {}
    except (InvalidId, TypeError):
        pass
    details = user.get("billing_details") or {}
    code = state_code(details.get("state", ""))
    return {"name": details.get("name") or user.get("company") or user.get("name") or payment.get("user_email", ""),
            "email": user.get("email") or payment.get("user_email", ""), "gstin": details.get("gstin", ""),
            "address": details.get("address", ""), "city": details.get("city", ""), "pincode": details.get("pincode", ""),
            "state": STATES.get(code, details.get("state", "")), "state_code": code,
            "country": details.get("country") or "India"}


def split_tax(amount: int, sells: dict, buys: dict, rate: float) -> dict:
    """Tax inside ``amount``. Same state: half CGST, half SGST. Another state or country: IGST."""
    none = {"taxable": amount, "cgst": 0, "sgst": 0, "igst": 0, "rate": 0.0, "note": "", "place": ""}
    if not sells["gstin"]:
        return none
    abroad = buys["country"].strip().lower() != "india"
    if abroad and sells["lut"]:
        return {**none, "place": buys["country"], "note": "Supply meant for export under bond or letter of undertaking without "
                                                          f"payment of integrated tax. LUT: {sells['lut']}"}
    taxable = int(round(amount * 100 / (100 + rate)))
    # Without a state from the customer, the law takes the seller's state
    code = buys["state_code"] or sells["state_code"]
    if abroad or code != sells["state_code"]:
        return {**none, "taxable": taxable, "igst": amount - taxable, "rate": rate,
                "place": buys["country"] if abroad else f"{STATES.get(code, '')} ({code})",
                "note": "Supply meant for export on payment of integrated tax" if abroad else ""}
    half = (amount - taxable) // 2  # both halves must be equal
    return {**none, "taxable": amount - 2 * half, "cgst": half, "sgst": half, "rate": rate,
            "place": f"{STATES[code]} ({code})" if code in STATES else ""}


# --------------------------------------------------------------------------- #
# Numbers: one unbroken series per financial year (April to March, Indian time)
# --------------------------------------------------------------------------- #
_numbering = threading.Lock()


def _series(kind: str, moment: datetime, test: bool) -> str:
    local = aware(moment).astimezone(IST)
    first = local.year if local.month >= 4 else local.year - 1
    prefix = "TEST" if test else (re.sub(r"[^A-Za-z0-9-]", "", str(settings.INVOICE_PREFIX)) or "INV")[:5]
    if kind == "credit_note":
        prefix = "TCN" if test else "CN"
    return f"{prefix}/{first % 100:02d}{(first + 1) % 100:02d}/"  # with 5 digits: at most 16 characters


def _next_number(db, series: str) -> str:
    db.counters.update_one({"_id": series}, {"$setOnInsert": {"value": 0}}, upsert=True)
    counter = db.counters.find_one_and_update({"_id": series}, {"$inc": {"value": 1}}, return_document=ReturnDocument.AFTER)
    return f"{series}{counter['value']:05d}"


def _issue(db, key: str, doc: dict) -> dict:
    """Save once per payment or refund, then give it the next number."""
    with _numbering:
        try:
            db.invoices.update_one({"_id": key}, {"$setOnInsert": {**doc, "number": None, "email_status": "pending",
                                                                   "email_tries": 0, "next_email_at": datetime.now(timezone.utc)}},
                                   upsert=True)
        except DuplicateKeyError:
            pass  # another process was first
        saved = db.invoices.find_one({"_id": key})
        if not saved.get("number"):
            number = _next_number(db, _series(saved["kind"], saved["date"], saved["test"]))
            db.invoices.update_one({"_id": key, "number": None}, {"$set": {"number": number}})
            saved = db.invoices.find_one({"_id": key})
    return saved


def invoice_for(db, payment: dict) -> dict:
    """The invoice of a paid order. Made the first time it is asked for."""
    key = f"inv_{payment['_id']}"
    saved = db.invoices.find_one({"_id": key})
    if not saved or not saved.get("number"):
        sells, buys = seller(), buyer(db, payment)
        plan = get_plan_config(payment["plan"])["name"]
        cycle = "1 year" if payment["billing_cycle"] == "annual" else "1 month"
        saved = _issue(db, key, {
            "kind": "invoice", "user_id": payment["user_id"], "payment": str(payment["_id"]),
            "razorpay_id": payment.get("payment_id"), "date": payment.get("paid_at") or datetime.now(timezone.utc),
            "test": bool(payment.get("test")), "seller": sells, "buyer": buys, "sac": str(settings.INVOICE_SAC or ""),
            "item": f"SEO Pilot {plan} plan, {cycle}", "period_start": payment.get("period_start"),
            "period_end": payment.get("period_end"), "currency": payment["currency"], "amount": payment["amount"],
            **split_tax(payment["amount"], sells, buys, float(settings.GST_RATE_PERCENT))})
    if not payment.get("invoice_id"):
        db.payments.update_one({"_id": payment["_id"]}, {"$set": {"invoice_id": key}})
    return saved


def credit_note_for(db, payment: dict, refund: dict) -> dict:
    """Money given back: same seller, buyer and tax split as the invoice it belongs to."""
    original = invoice_for(db, payment)
    key = f"cn_{refund['_id']}"
    saved = db.invoices.find_one({"_id": key})
    if saved and saved.get("number"):
        return saved
    return _issue(db, key, {
        **{k: original[k] for k in ("user_id", "payment", "razorpay_id", "test", "seller", "buyer", "sac", "currency")},
        "kind": "credit_note", "date": refund.get("processed_at") or datetime.now(timezone.utc),
        "item": f"Refund: {original['item']}", "period_start": None, "period_end": None, "amount": refund["amount"],
        "original": {"number": original["number"], "date": original["date"]},
        **split_tax(refund["amount"], original["seller"], original["buyer"], original["rate"])})


# --------------------------------------------------------------------------- #
# The printed page
# --------------------------------------------------------------------------- #
def _day(value: datetime | None) -> str:
    return aware(value).astimezone(IST).strftime("%d %b %Y") if value else ""


def title_of(doc: dict) -> str:
    if doc["kind"] == "credit_note":
        return "Credit note"
    return "Tax invoice" if doc["seller"]["gstin"] else "Invoice"


def _party(heading: str, who: dict) -> str:
    place = " ".join(x for x in (who.get("city"), who.get("pincode")) if x)
    state = f"{who['state']} ({who['state_code']})" if who.get("state_code") else who.get("state", "")
    country = who.get("country", "")
    lines = [who.get("address"), place, state, "" if country == "India" else country,
             f"GSTIN: {who['gstin']}" if who.get("gstin") else "", who.get("email"), who.get("phone")]
    body = "<br>".join(escape(str(line)).replace("\n", "<br>") for line in lines if line)
    return (f'<td style="width:50%;vertical-align:top;padding:0 16px 20px 0;overflow-wrap:anywhere"><div style="color:#6b7280;font-size:12px">{heading}</div>'
            f"<strong>{escape(str(who['name']))}</strong><br>{body}</td>")


def render(doc: dict) -> str:
    """A complete page: shown in the app, printed or saved as PDF, and sent as the email."""
    cur = doc["currency"]
    cell = 'style="padding:9px 8px;border-bottom:1px solid #e5e7eb;text-align:left;vertical-align:top"'
    right = 'style="padding:9px 8px;border-bottom:1px solid #e5e7eb;text-align:right;white-space:nowrap;vertical-align:top"'
    facts = [("Number", doc["number"]), ("Date", _day(doc["date"]))]
    if doc.get("original"):
        facts.append(("For invoice", f"{doc['original']['number']} of {_day(doc['original']['date'])}"))
    if doc["place"]:
        facts.append(("Place of supply", doc["place"]))
    facts.append(("Payment ID", doc.get("razorpay_id") or ""))
    period = f"<br><small style=\"color:#6b7280\">{_day(doc['period_start'])} to {_day(doc['period_end'])}</small>" if doc.get("period_end") else ""
    rate = f"{doc['rate']:g}"
    half = f"{doc['rate'] / 2:g}"
    sums = [("Taxable value", doc["taxable"])] if doc["seller"]["gstin"] else []
    sums += [(label, doc[key]) for key, label in (
        ("cgst", f"CGST {half}%"), ("sgst", f"SGST/UTGST {half}%"), ("igst", f"IGST {rate}%")) if doc[key]]
    total = "Total refunded" if doc["kind"] == "credit_note" else "Total paid"
    rows = "".join(f'<tr><td colspan="2" {right}>{label}</td><td {right}>{money(value, cur)}</td></tr>' for label, value in sums)
    foot = [doc.get("note", "")]
    if doc["seller"]["gstin"]:
        foot.append("Tax payable on reverse charge: No.")
    foot.append("Made by computer, so no signature is needed.")
    test = ('<p style="background:#fef3c7;padding:8px 12px;margin:0 0 20px"><strong>Test payment.</strong> No real money was paid. '
            "This is not a valid invoice.</p>") if doc["test"] else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{escape(title_of(doc))} {escape(doc['number'].replace('/', '-'))}</title>
<style>@page{{size:A4;margin:16mm}}</style></head>
<body style="margin:0;background:#fff"><div style="font-family:Arial,sans-serif;font-size:14px;line-height:1.5;color:#1f2937;max-width:720px;margin:auto;padding:24px">
{test}<h1 style="font-size:24px;margin:0 0 16px">{title_of(doc)}</h1>
<table style="border-collapse:collapse;margin-bottom:20px">{"".join(f'<tr><td style="color:#6b7280;padding:1px 24px 1px 0">{k}</td><td>{escape(str(v))}</td></tr>' for k, v in facts)}</table>
<table style="width:100%;border-collapse:collapse;table-layout:fixed"><tr>{_party("From", doc["seller"])}{_party("To", doc["buyer"])}</tr></table>
<table style="width:100%;border-collapse:collapse"><tr><th {cell}>Description</th><th {cell}>SAC</th><th {right}>Amount</th></tr>
<tr><td {cell}>{escape(doc["item"])}{period}</td><td {cell}>{escape(doc["sac"])}</td><td {right}>{money(doc["taxable"], cur)}</td></tr>
{rows}<tr><td colspan="2" {right}><strong>{total}</strong></td><td {right}><strong>{money(doc["amount"], cur)}</strong></td></tr></table>
<p style="color:#6b7280;font-size:12px;margin-top:20px">{"<br>".join(escape(line) for line in foot if line)}</p>
</div></body></html>"""


# --------------------------------------------------------------------------- #
# Email
# --------------------------------------------------------------------------- #
def send(doc: dict) -> None:
    title, seller_name = title_of(doc), doc["seller"]["name"]
    amount = money(doc["amount"], doc["currency"])
    opening = f"We have refunded {amount}." if doc["kind"] == "credit_note" else f"We received your payment of {amount}. Thank you."
    text = (f"Hi {doc['buyer']['name']},\n\n{opening}\n{title} {doc['number']}: {doc['item']}.\n\n"
            f"You can open and print it on the Billing page: {settings.FRONTEND_ORIGIN.rstrip('/')}/billing")
    subject = " ".join(f"{'Test: ' if doc['test'] else ''}{title} {doc['number']} from {seller_name}".split())
    send_email(doc["buyer"]["email"], subject, text, render(doc))


def send_waiting(db, moment: datetime | None = None) -> int:
    """Email new invoices. Tried again later when the mail server is down."""
    if not smtp_configured():
        return 0
    moment, sent = moment or datetime.now(timezone.utc), 0
    for doc in list(db.invoices.find({"email_status": "pending"})):
        if not doc.get("number") or aware(doc["next_email_at"]) > moment:
            continue
        tries = doc["email_tries"] + 1
        claimed = db.invoices.find_one_and_update(
            {"_id": doc["_id"], "email_status": "pending", "email_tries": doc["email_tries"]},
            {"$set": {"email_tries": tries, "next_email_at": moment + timedelta(minutes=10 * 2 ** tries)}})
        if not claimed:
            continue
        try:
            send(doc)
        except Exception as error:
            logger.warning("Invoice email failed: %s", type(error).__name__)
            if tries >= EMAIL_TRIES:
                db.invoices.update_one({"_id": doc["_id"]}, {"$set": {"email_status": "failed"}})
            continue
        db.invoices.update_one({"_id": doc["_id"]}, {"$set": {"email_status": "sent", "emailed_at": moment}})
        sent += 1
    return sent


def open_invoice(db, invoice_id: str, user_id: str | None = None) -> dict:
    """``user_id`` limits it to the customer's own invoices."""
    doc = db.invoices.find_one({"_id": invoice_id, **({"user_id": user_id} if user_id else {})})
    if not doc or not doc.get("number"):
        raise HTTPException(404, "This invoice does not exist")
    return doc
