"""Razorpay checkout: nobody gets a paid plan without paying for it."""

import hashlib
import hmac
import json

import httpx
import pytest

from app.config.settings import settings
from app.services import payment_service
from tests.test_saas_platform import _register_and_headers, client, fake_db  # noqa: F401 (fixtures)


def sign(secret, message):
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


@pytest.fixture
def razorpay(monkeypatch):
    """A stand-in for Razorpay's API. Tests change ``payment`` to describe what was paid."""
    for key, value in (("KEY_ID", "rzp_test_1"), ("KEY_SECRET", "shh"), ("WEBHOOK_SECRET", "hook")):
        monkeypatch.setattr(settings._base, f"RAZORPAY_{key}", value)
    state = {"orders": [], "payment": {}}

    def answer(request):
        if request.url.path.endswith("/orders"):
            state["orders"].append(json.loads(request.content))
            return httpx.Response(200, json={"id": f"order_{len(state['orders'])}"})
        if request.url.path.endswith("/capture"):
            state["payment"]["status"] = "captured"
        return httpx.Response(200, json=state["payment"])

    monkeypatch.setattr(payment_service, "_client", lambda: httpx.Client(transport=httpx.MockTransport(answer)))
    return state


def plan_of(client, headers):
    return client.get("/api/subscription/current", headers=headers).json()["subscription"]["plan"]


def confirm(client, headers, order="order_1", payment="pay_1", signature=None):
    return client.post("/api/subscription/checkout/confirm", headers=headers, json={
        "razorpay_order_id": order, "razorpay_payment_id": payment,
        "razorpay_signature": signature or sign("shh", f"{order}|{payment}".encode())})


def test_paid_plan_needs_a_payment(client, razorpay):
    _, headers = _register_and_headers(client, "Pay", "pay@example.com")
    assert client.post("/api/subscription/upgrade", json={"plan": "business"}, headers=headers).status_code == 402
    order = client.post("/api/subscription/checkout", json={"plan": "business", "billing_cycle": "annual", "amount": 1}, headers=headers).json()
    assert order["amount"] == razorpay["orders"][0]["amount"] == int(settings.PLAN_BUSINESS_PRICE_ANNUAL) * 12 * 100
    good = {"id": "pay_1", "order_id": "order_1", "status": "authorized", "amount": order["amount"], "currency": settings.CURRENCY}

    razorpay["payment"] = good
    assert confirm(client, headers, signature="0" * 64).status_code == 400
    razorpay["payment"] = {**good, "amount": 100, "status": "captured"}
    assert confirm(client, headers).status_code == 400
    razorpay["payment"] = {**good, "status": "failed"}
    assert confirm(client, headers).status_code == 400
    assert plan_of(client, headers) == "basic"

    _, other = _register_and_headers(client, "Other", "other@example.com")
    assert confirm(client, other).status_code == 404

    razorpay["payment"] = dict(good)
    assert confirm(client, headers).json()["activated"] is True and plan_of(client, headers) == "business"
    credits = client.get("/api/credits/balance", headers=headers).json()["remaining_credits"]
    assert confirm(client, headers).json()["activated"] is False  # sent twice, credited once
    assert client.get("/api/credits/balance", headers=headers).json()["remaining_credits"] == credits


def test_webhook_completes_a_payment_once(client, razorpay):
    _, headers = _register_and_headers(client, "Hook", "hook@example.com")
    amount = client.post("/api/subscription/checkout", json={"plan": "professional"}, headers=headers).json()["amount"]
    body = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": {
        "id": "pay_9", "order_id": "order_1", "status": "captured", "amount": amount, "currency": settings.CURRENCY}}}}).encode()

    def call(signature):
        return client.post("/api/subscription/webhook", content=body, headers={"X-Razorpay-Signature": signature}).status_code

    assert call("bad") == 400 and plan_of(client, headers) == "basic"
    assert call(sign("hook", body)) == 200 and plan_of(client, headers) == "professional"
    credits = client.get("/api/credits/balance", headers=headers).json()["remaining_credits"]
    assert call(sign("hook", body)) == 200
    assert client.get("/api/credits/balance", headers=headers).json()["remaining_credits"] == credits


def test_without_keys_a_live_server_gives_nothing_away(client, monkeypatch):
    _, headers = _register_and_headers(client, "Live", "live@example.com")
    for key in ("KEY_ID", "KEY_SECRET", "WEBHOOK_SECRET"):
        monkeypatch.setattr(settings._base, f"RAZORPAY_{key}", "")
    monkeypatch.setattr(settings._base, "ENVIRONMENT", "production")
    assert client.post("/api/subscription/upgrade", json={"plan": "business"}, headers=headers).status_code == 503
    assert client.post("/api/subscription/checkout", json={"plan": "business"}, headers=headers).status_code == 503
    assert client.post("/api/subscription/upgrade", json={"plan": "basic"}, headers=headers).status_code == 200
    assert client.post("/api/subscription/webhook", content=b"{}", headers={"X-Razorpay-Signature": sign("", b"{}")}).status_code == 400
