"""Invoices, refunds, missed payments and reminders around a Razorpay payment."""

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.config.settings import settings
from app.services import invoice_service, payment_followup, payment_service
from app.services.invoice_service import aware, money, split_tax, valid_gstin
from tests.test_payments import confirm, plan_of, sign
from tests.test_saas_platform import _register_and_headers, client, fake_db  # noqa: F401 (fixtures)

REQUEST = "11111111-aaaa-bbbb-cccc-000000000001"


class FakeRazorpay:
    """Keeps orders, payments and refunds like the real one, and can lose an answer."""

    def __init__(self):
        self.orders, self.payments, self.refunds, self.keys = {}, {}, {}, {}
        self.silent = False

    def pay(self, order_id, status="captured", payment_id="pay_1"):
        order = self.orders[order_id]
        self.payments[payment_id] = {"id": payment_id, "order_id": order_id, "status": status, "amount": order["amount"],
                                     "currency": order["currency"], "refunded": 0}

    def answer(self, request):
        parts = request.url.path.split("/")[2:]
        data = json.loads(request.content) if request.content else {}
        if parts == ["orders"]:
            order = {"id": f"order_{len(self.orders) + 1}", **data}
            self.orders[order["id"]] = order
            return httpx.Response(200, json=order)
        if parts[0] == "orders":
            return httpx.Response(200, json={"items": [p for p in self.payments.values() if p["order_id"] == parts[1]]})
        payment = self.payments[parts[1]]
        if parts[2:] == ["capture"]:
            payment["status"] = "captured"
        elif parts[2:] == ["refunds"]:
            return httpx.Response(200, json={"items": [r for r in self.refunds.values() if r["payment_id"] == payment["id"]]})
        elif parts[2:] == ["refund"]:
            key = request.headers["x-refund-idempotency"]
            if key not in self.keys:
                if payment["refunded"] + data["amount"] > payment["amount"]:
                    return httpx.Response(400, json={"error": {"description": "Too much"}})
                payment["refunded"] += data["amount"]
                refund = {"id": f"rfnd_{len(self.refunds) + 1}", "payment_id": payment["id"], "amount": data["amount"],
                          "status": "processed", "notes": data["notes"]}
                self.refunds[refund["id"]] = self.keys[key] = refund
            if self.silent:
                raise httpx.ReadTimeout("no answer")
            return httpx.Response(200, json=self.keys[key])
        return httpx.Response(200, json=payment)


@pytest.fixture
def razorpay(monkeypatch):
    for key, value in {"RAZORPAY_KEY_ID": "rzp_live_1", "RAZORPAY_KEY_SECRET": "shh", "RAZORPAY_WEBHOOK_SECRET": "hook",
                       "CURRENCY": "INR", "COMPANY_NAME": "Acme <SEO>", "COMPANY_GSTIN": "27AAPFU0939F1ZV",
                       "COMPANY_ADDRESS": "1 Main Road", "COMPANY_STATE": "", "COMPANY_LUT": "", "INVOICE_PREFIX": "INV",
                       "GST_RATE_PERCENT": 18.0, "PLAN_PRO_PRICE_MONTHLY": 999}.items():
        monkeypatch.setattr(settings._base, key, value)
    fake = FakeRazorpay()
    monkeypatch.setattr(payment_service, "_client", lambda: httpx.Client(transport=httpx.MockTransport(fake.answer)))
    return fake


@pytest.fixture
def outbox(monkeypatch):
    """Nothing in these tests may reach a real mail server."""
    sent = []

    def send(to, subject, text, html=None, attachments=None):
        sent.append({"to": to, "subject": subject, "text": text, "html": html})
        return True

    for module in (invoice_service, payment_followup):
        monkeypatch.setattr(module, "send_email", send)
        monkeypatch.setattr(module, "smtp_configured", lambda: True)
    return sent


def admin_of(client, fake_db):
    _, headers = _register_and_headers(client, "Boss", "boss@example.com")
    fake_db.users.update_one({"email": "boss@example.com"}, {"$set": {"role": "super_admin"}})
    return headers


def buy(client, headers, razorpay, plan="professional", cycle="monthly"):
    order = client.post("/api/subscription/checkout", json={"plan": plan, "billing_cycle": cycle}, headers=headers).json()
    payment_id = f"pay_{len(razorpay.payments) + 1}"
    razorpay.pay(order["order_id"], payment_id=payment_id)
    assert confirm(client, headers, order["order_id"], payment_id).json()["activated"] is True
    return order


def hook(client, event, **payload):
    body = json.dumps({"event": event, "payload": {k: {"entity": v} for k, v in payload.items()}}).encode()
    return client.post("/api/subscription/webhook", content=body, headers={"X-Razorpay-Signature": sign("hook", body)})


def test_tax_is_inside_the_price():
    assert valid_gstin("27AAPFU0939F1ZV") and not valid_gstin("27AAPFU0939F1ZW") and not valid_gstin("99AAPFU0939F1ZV")
    sells = {"gstin": "27AAPFU0939F1ZV", "state_code": "27", "lut": ""}
    home = {"country": "India", "state_code": "27"}
    for amount in (100, 99900, 249900, 2998801):
        tax = split_tax(amount, sells, home, 18)
        assert tax["cgst"] == tax["sgst"] > 0 and tax["taxable"] + tax["cgst"] + tax["sgst"] == amount
        assert abs(tax["taxable"] * 0.18 - 2 * tax["cgst"]) < 2
    other = split_tax(118000, sells, {"country": "India", "state_code": "33"}, 18)
    assert (other["taxable"], other["igst"], other["cgst"], other["place"]) == (100000, 18000, 0, "Tamil Nadu (33)")
    assert split_tax(118000, sells, {"country": "India", "state_code": ""}, 18)["cgst"] == 9000  # state unknown
    abroad = {"country": "Canada", "state_code": ""}
    assert split_tax(118000, sells, abroad, 18)["igst"] == 18000
    with_lut = split_tax(118000, {**sells, "lut": "AD27"}, abroad, 18)
    assert with_lut["taxable"] == 118000 and "without payment" in with_lut["note"]
    assert split_tax(118000, {**sells, "gstin": ""}, home, 18)["taxable"] == 118000  # not registered: no GST
    assert money(123456789, "INR") == "₹12,34,567.89" and money(99900, "INR") == "₹999.00"
    assert money(123456789, "USD") == "$1,234,567.89"


def test_invoice_numbers_restart_each_financial_year(fake_db):
    doc = {"kind": "invoice", "test": False}
    def number(key, day):
        return invoice_service._issue(fake_db, key, {**doc, "date": day})["number"]
    assert number("a", datetime(2027, 3, 31, 18, 0, tzinfo=timezone.utc)) == "INV/2627/00001"
    assert number("b", datetime(2027, 3, 31, 19, 0, tzinfo=timezone.utc)) == "INV/2728/00001"  # 1 April in India
    assert number("c", datetime(2027, 6, 1, tzinfo=timezone.utc)) == "INV/2728/00002"
    assert number("a", datetime(2027, 6, 1, tzinfo=timezone.utc)) == "INV/2627/00001"  # asked twice, numbered once


def test_paying_makes_one_invoice_and_one_email(client, fake_db, razorpay, outbox):
    _, headers = _register_and_headers(client, "<b>Eve</b>", "eve@example.com")
    _, other = _register_and_headers(client, "Mallory", "mallory@example.com")
    save = lambda **d: client.put("/api/subscription/billing-details", headers=headers, json=d)  # noqa: E731
    assert save(gstin="29AAPFU0939F1ZV").status_code == 422
    assert save(gstin="27AAPFU0939F1ZV", state="Kerala").status_code == 422
    assert save(state="Atlantis").status_code == 422
    assert save(name="Eve & Sons", state="Tamil Nadu", address="<script>alert(1)</script>").status_code == 200
    buy(client, headers, razorpay)

    [row] = client.get("/api/subscription/payments", headers=headers).json()["payments"]
    [paper] = row["documents"]
    assert row["status"] == "paid" and paper["number"].startswith("INV/") and paper["number"].endswith("/00001")
    page = client.get(f"/api/subscription/invoices/{paper['id']}", headers=headers).json()
    assert page["title"] == "Tax invoice" and "IGST 18%" in page["html"] and "CGST" not in page["html"]
    assert "Eve &amp; Sons" in page["html"] and "<script" not in page["html"] and "Acme &lt;SEO&gt;" in page["html"]
    assert client.get(f"/api/subscription/invoices/{paper['id']}", headers=other).status_code == 404
    assert client.get("/api/subscription/payments", headers=other).json()["payments"] == []

    # Later changes do not rewrite the past
    save(name="New name")
    assert "Eve &amp; Sons" in client.get(f"/api/subscription/invoices/{paper['id']}", headers=headers).json()["html"]

    assert invoice_service.send_waiting(fake_db) == 1 and invoice_service.send_waiting(fake_db) == 0
    assert outbox[0]["to"] == "eve@example.com" and paper["number"] in outbox[0]["subject"]
    assert payment_followup.missing_invoices(fake_db) == 0


def test_invoice_email_is_tried_again(client, fake_db, razorpay, outbox, monkeypatch):
    _, headers = _register_and_headers(client, "Eve", "eve@example.com")
    buy(client, headers, razorpay)
    def down(*args, **kwargs):
        raise OSError("mail server down")
    with monkeypatch.context() as broken:
        broken.setattr(invoice_service, "send_email", down)
        assert invoice_service.send_waiting(fake_db) == 0
    assert invoice_service.send_waiting(fake_db) == 0  # not at once
    assert invoice_service.send_waiting(fake_db, datetime.now(timezone.utc) + timedelta(hours=1)) == 1


def test_closed_browser_without_webhook(client, fake_db, razorpay):
    _, headers = _register_and_headers(client, "Gone", "gone@example.com")
    for _ in range(2):
        client.post("/api/subscription/checkout", json={"plan": "business"}, headers=headers)
    razorpay.pay("order_1", status="authorized")
    assert payment_followup.settle_open(fake_db) == 0  # too early to ask
    later = datetime.now(timezone.utc) + timedelta(minutes=5)
    assert payment_followup.settle_open(fake_db, later) == 1 and plan_of(client, headers) == "business"
    assert payment_followup.settle_open(fake_db, later) == 0
    left = fake_db.payments.find_one({"order_id": "order_2"})
    assert left["status"] == "created" and aware(left["next_check_at"]) > later
    payment_followup.settle_open(fake_db, later + timedelta(days=4))
    assert fake_db.payments.find_one({"order_id": "order_2"})["next_check_at"] is None  # gives up in the end


def test_failed_card_then_success(client, fake_db, razorpay):
    _, headers = _register_and_headers(client, "Card", "card@example.com")
    client.post("/api/subscription/checkout", json={"plan": "professional"}, headers=headers)
    assert client.get("/api/subscription/payments", headers=headers).json()["payments"] == []
    assert hook(client, "payment.failed", payment={"id": "pay_0", "order_id": "order_1", "error_description": "Card declined"}).status_code == 200
    [row] = client.get("/api/subscription/payments", headers=headers).json()["payments"]
    assert row["status"] == "failed" and row["last_error"] == "Card declined" and plan_of(client, headers) == "basic"
    razorpay.pay("order_1")
    assert hook(client, "payment.captured", payment=razorpay.payments["pay_1"]).status_code == 200
    [row] = client.get("/api/subscription/payments", headers=headers).json()["payments"]
    assert row["status"] == "paid" and row["last_error"] == "" and plan_of(client, headers) == "professional"
    hook(client, "payment.failed", payment={"id": "pay_0", "order_id": "order_1"})  # late message
    assert client.get("/api/subscription/payments", headers=headers).json()["payments"][0]["status"] == "paid"
    assert hook(client, "something.new").status_code == 200


def test_renewing_early_keeps_the_days(client, fake_db, razorpay):
    _, headers = _register_and_headers(client, "Early", "early@example.com")
    ends = lambda: aware(fake_db.users.find_one({"email": "early@example.com"})["subscription"]["expires_at"])  # noqa: E731
    buy(client, headers, razorpay)
    first = ends()
    buy(client, headers, razorpay)
    assert ends() == first + timedelta(days=30)
    second = fake_db.payments.find_one({"order_id": "order_2"})
    assert second["period_start"] == first and second["period_end"] == ends()
    buy(client, headers, razorpay, "business")  # another plan starts today
    assert timedelta(days=29) < ends() - datetime.now(timezone.utc) <= timedelta(days=30)


def test_refunds(client, fake_db, razorpay, outbox):
    admin = admin_of(client, fake_db)
    _, headers = _register_and_headers(client, "Back", "back@example.com")
    amount = buy(client, headers, razorpay)["amount"]
    [row] = client.get("/api/admin/payments", headers=admin).json()["payments"]
    url = f"/api/admin/payments/{row['id']}/refund"
    ask = lambda who=admin, **d: client.post(url, headers=who, json={"request_id": REQUEST, **d})  # noqa: E731
    assert ask(headers).status_code == 403 and client.get("/api/admin/payments", headers=headers).status_code == 403
    assert ask(amount=amount + 1).status_code == 400 and ask(amount=1).status_code == 400

    razorpay.silent = True  # the money goes back, but the answer is lost
    assert ask(amount=10000, reason="Sorry").status_code == 502
    razorpay.silent = False
    assert client.post(url, headers=admin, json={"request_id": REQUEST[:-1] + "9", "amount": amount}).status_code == 400  # finds the lost one
    assert ask(amount=10000).status_code == 200 and ask(amount=10000).status_code == 200
    assert razorpay.payments["pay_1"]["refunded"] == 10000 and len(razorpay.refunds) == 1
    assert plan_of(client, headers) == "professional"

    for _ in range(2):  # the webhook tells the same story again
        assert hook(client, "refund.processed", refund=razorpay.refunds["rfnd_1"]).status_code == 200
    data = client.get("/api/admin/payments", headers=admin).json()
    assert data["payments"][0]["status"] == "partly_refunded" and data["payments"][0]["refunded_amount"] == 10000
    assert data["totals"] == [{"test": False, "currency": "INR", "count": 1, "received": amount, "refunded": 10000, "this_month": amount}]

    assert client.post(url, headers=admin, json={"request_id": REQUEST[:-1] + "2", "end_plan": True}).status_code == 200
    assert plan_of(client, headers) == "basic" and razorpay.payments["pay_1"]["refunded"] == amount
    assert client.post(url, headers=admin, json={"request_id": REQUEST[:-1] + "3"}).status_code == 400
    [row] = client.get("/api/subscription/payments", headers=headers).json()["payments"]
    notes = [d for d in row["documents"] if d["kind"] == "credit_note"]
    assert row["status"] == "refunded" and [n["number"][-5:] for n in notes] == ["00001", "00002"]
    html = client.get(f"/api/subscription/invoices/{notes[0]['id']}", headers=headers).json()["html"]
    assert "Credit note" in html and "₹100.00" in html and row["documents"][0]["number"] in html

    today = datetime.now(invoice_service.IST).date()
    sheet = client.get("/api/admin/payments/export", headers=admin, params={"start": today, "end": today}).text
    assert len(sheet.strip().splitlines()) == 4 and "-100.0" in sheet


def test_refund_made_on_razorpays_website(client, fake_db, razorpay):
    admin = admin_of(client, fake_db)
    _, headers = _register_and_headers(client, "Web", "web@example.com")
    amount = buy(client, headers, razorpay)["amount"]
    entity = {"id": "rfnd_x", "payment_id": "pay_1", "amount": amount, "status": "pending", "notes": []}
    hook(client, "refund.created", refund=entity)
    assert client.get("/api/subscription/payments", headers=headers).json()["payments"][0]["status"] == "refunded"
    hook(client, "refund.failed", refund={**entity, "status": "failed"})
    [row] = client.get("/api/admin/payments", headers=admin).json()["payments"]
    assert row["status"] == "paid" and len(row["documents"]) == 1 and plan_of(client, headers) == "professional"
    hook(client, "payment.dispute.created", dispute={"payment_id": "pay_1"})
    assert client.get("/api/admin/payments", headers=admin, params={"status": "attention"}).json()["total"] == 1
    hook(client, "payment.dispute.won", dispute={"payment_id": "pay_1"})
    assert client.get("/api/admin/payments", headers=admin).json()["attention"] == 0


def test_paid_after_the_account_was_deleted(client, fake_db, razorpay):
    admin = admin_of(client, fake_db)
    _, headers = _register_and_headers(client, "Del", "del@example.com")
    client.post("/api/subscription/checkout", json={"plan": "business"}, headers=headers)
    fake_db.users.delete_one({"email": "del@example.com"})
    razorpay.pay("order_1")
    assert hook(client, "payment.captured", payment=razorpay.payments["pay_1"]).status_code == 404
    [row] = client.get("/api/admin/payments", headers=admin, params={"status": "attention"}).json()["payments"]
    assert row["attention"] and row["status"] == "open"
    assert client.post(f"/api/admin/payments/{row['id']}/refund", headers=admin, json={"request_id": REQUEST, "end_plan": True}).status_code == 200
    data = client.get("/api/admin/payments", headers=admin).json()
    assert data["attention"] == 0 and data["payments"][0]["status"] == "refunded"


def test_reminders(client, fake_db, razorpay, outbox, monkeypatch):
    _, headers = _register_and_headers(client, "Rem", "rem@example.com")
    _register_and_headers(client, "Gift", "gift@example.com")  # a plan given by an admin gets no bill
    buy(client, headers, razorpay)
    ends = fake_db.users.find_one({"email": "rem@example.com"})["subscription"]["expires_at"]
    fake_db.users.update_one({"email": "gift@example.com"}, {"$set": {"subscription.plan": "business", "subscription.expires_at": ends}})
    at = lambda days: payment_followup.remind(fake_db, ends - timedelta(days=days))  # noqa: E731
    assert [at(10), at(6), at(5), at(1), at(0.5), at(-4)] == [0, 1, 0, 1, 0, 0]
    assert {m["to"] for m in outbox} == {"rem@example.com"} and "ends on" in outbox[0]["subject"]
    monkeypatch.setattr(settings._base, "PAYMENT_REMINDERS", False)
    assert at(-1) == 0


def test_setup_checklist(client, fake_db, razorpay, monkeypatch):
    admin = admin_of(client, fake_db)
    steps = lambda: {s["name"]: s["ok"] for s in client.get("/api/admin/payments/setup", headers=admin).json()["steps"]}  # noqa: E731
    monkeypatch.setattr(settings._base, "RAZORPAY_MODE", "test")
    assert steps()["Mode"] is False and steps()["Razorpay keys"] and steps()["GST"] and not steps()["Webhook messages"]
    monkeypatch.setattr(settings._base, "RAZORPAY_MODE", "live")
    hook(client, "order.paid")
    assert steps()["Mode"] and steps()["Webhook messages"]
    monkeypatch.setattr(settings._base, "RAZORPAY_MODE", "test")
    monkeypatch.setattr(settings._base, "RAZORPAY_KEY_ID", "rzp_test_1")
    assert steps()["Mode"]
    monkeypatch.setattr(settings._base, "ENVIRONMENT", "production")
    assert steps()["Mode"] is False  # test cards would open paid plans to everyone
