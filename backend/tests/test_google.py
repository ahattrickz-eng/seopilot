"""Sign in with Google, and the Google data sources."""

from urllib.parse import parse_qs, urlparse

import pytest

from app.analytics import google_account, sources
from app.analytics.connectors import google_api
from app.config.settings import settings
from tests.fake_google import FakeGoogle
from tests.test_saas_platform import _register_and_headers, client, fake_db  # noqa: F401 (fixtures)

API = "/api/insights"


@pytest.fixture
def google(monkeypatch):
    fake = FakeGoogle()
    monkeypatch.setattr(google_account, "_client", fake.client)
    monkeypatch.setattr(google_api, "_client", fake.client)
    monkeypatch.setattr(settings._base, "GOOGLE_OAUTH_CLIENT_ID", "client-id")
    monkeypatch.setattr(settings._base, "GOOGLE_OAUTH_CLIENT_SECRET", "client-secret")
    google_account._tokens.clear()
    sources.forget()
    yield fake
    google_account._tokens.clear()
    sources.forget()


@pytest.fixture
def me(client):
    return _register_and_headers(client, "Ann", "ann@example.com")[1]


def begin(client, headers, fake, connector):
    r = client.post(f"{API}/google/start", json={"connector": connector}, headers=headers)
    assert r.status_code == 200, r.text
    ask = {k: v[0] for k, v in parse_qs(urlparse(r.json()["url"]).query).items()}
    fake.asked = ask["scope"].split()[-1]
    return ask


def sign_in(client, headers, fake, connector):
    state = begin(client, headers, fake, connector)["state"]
    r = client.post(f"{API}/google/finish", json={"state": state, "code": "good-code"}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["account"]


def test_sign_in_is_safe(client, fake_db, google, me):
    _, stranger = _register_and_headers(client, "Bob", "bob@example.com")
    ask = begin(client, me, google, "ga4")
    assert ask["client_id"] == "client-id" and ask["code_challenge_method"] == "S256" and ask["access_type"] == "offline"
    assert ask["redirect_uri"].endswith("/insights/google") and ask["scope"].endswith("analytics.readonly")
    assert ask["state"] not in str(list(fake_db.insight_google_states.find({})))  # only its hash is kept

    def finish(headers, code="good-code", state=ask["state"]):
        return client.post(f"{API}/google/finish", json={"state": state, "code": code}, headers=headers)

    assert finish(stranger).status_code == 400  # somebody else cannot use my sign-in
    assert client.post(f"{API}/google/finish", json={"state": ask["state"], "code": "good-code"}).status_code in (401, 403)
    done = finish(me)
    assert done.status_code == 200 and done.json()["account"]["email"] == "owner@example.com"
    assert "refresh" not in done.text
    assert finish(me).status_code == 400  # only once
    saved = fake_db.insight_google_accounts.find_one({})
    assert saved["refresh_token"].startswith("enc:v1:") and "access" not in saved

    late = begin(client, me, google, "ga4")["state"]
    fake_db.insight_google_states.update_one({}, {"$set": {"expires": 1}})
    assert "no longer valid" in finish(me, state=late).json()["detail"]
    assert "Malformed" in finish(me, "bad-code", begin(client, me, google, "ga4")["state"]).json()["detail"]

    account = done.json()["account"]["id"]
    assert client.get(f"{API}/google/accounts", headers=stranger).json()["accounts"] == []
    assert client.get(f"{API}/google/accounts/{account}/choices?connector=ga4", headers=stranger).status_code == 400
    config = {"account": account, "property_id": "123456"}
    assert client.post(f"{API}/sources/test", json={"connector": "ga4", "config": config}, headers=stranger).status_code == 400
    assert client.delete(f"{API}/google/accounts/{account}", headers=stranger).status_code == 400


def test_permission_for_each_product(client, fake_db, google, me):
    account = sign_in(client, me, google, "ga4")
    r = client.get(f"{API}/google/accounts/{account['id']}/choices?connector=google_ads", headers=me)
    assert r.status_code == 400 and "not given access" in r.json()["detail"]
    google.scope = "openid email https://www.googleapis.com/auth/analytics.readonly {asked}"  # Google adds up what was given
    again = sign_in(client, me, google, "google_ads")
    assert again["id"] == account["id"] and len(again["scopes"]) == 4
    google.scope = "openid email"  # the customer left the box empty
    state = begin(client, me, google, "tag_manager")["state"]
    r = client.post(f"{API}/google/finish", json={"state": state, "code": "good-code"}, headers=me)
    assert r.status_code == 400 and "tick the box" in r.json()["detail"]
    assert client.post(f"{API}/google/start", json={"connector": "web"}, headers=me).status_code == 400


@pytest.mark.parametrize("connector,key,label,columns,rows", [
    ("ga4", "property_id", "Main website (My company)", ["Date", "Channel", "Device"], 28),
    ("search_console", "site", "example.com", ["Date", "Query", "Clicks"], 2),
    ("google_ads", "customer", "Client shop (333-333-3333)", ["Date", "Campaign", "Campaign type"], 28),
    ("tag_manager", "container", "example.com (GTM-ABC)", ["Kind", "Type", "Status"], 6),
])
def test_choose_connect_and_get_a_dashboard(client, fake_db, google, me, connector, key, label, columns, rows):
    account = sign_in(client, me, google, connector)["id"]
    choices = client.get(f"{API}/google/accounts/{account}/choices?connector={connector}", headers=me).json()["choices"]
    assert choices[0]["label"] == label
    config = {"account": account, key: choices[0]["value"]}
    made = client.post(f"{API}/sources", json={"connector": connector, "config": config, "name": "G"}, headers=me)
    assert made.status_code == 200, made.text
    source = made.json()["source"]
    assert [f["name"] for f in source["fields"]][:3] == columns and source["row_count"] == rows

    board = client.post(f"{API}/sources/{source['id']}/dashboard", headers=me).json()["dashboard"]
    widgets = board["pages"][0]["widgets"]
    assert {"scorecard", "bar", "table"} <= {w["type"] for w in widgets}
    for w in widgets:
        if w["type"] != "ctl_date":
            r = client.post(f"{API}/query", json={"widget": w, "page": widgets, "state": {}}, headers=me)
            assert r.status_code == 200, (w["title"], r.text)
    boxes = [(w["x"], w["y"], w["x"] + w["w"], w["y"] + w["h"]) for w in widgets]
    assert not any(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
                   for i, a in enumerate(boxes) for b in boxes[i + 1:])

    assert "Still used by" in client.delete(f"{API}/google/accounts/{account}", headers=me).json()["detail"]
    client.delete(f"{API}/dashboards/{board['id']}", headers=me)
    assert client.delete(f"{API}/sources/{source['id']}", headers=me).status_code == 200
    assert client.delete(f"{API}/google/accounts/{account}", headers=me).status_code == 200
    assert google.asked_of("/revoke") and fake_db.insight_google_accounts.count_documents({}) == 0


def test_google_ads_numbers_and_accounts(client, fake_db, google, me):
    account = sign_in(client, me, google, "google_ads")["id"]
    choices = client.get(f"{API}/google/accounts/{account}/choices?connector=google_ads", headers=me).json()["choices"]
    assert [c["value"] for c in choices] == ["3333333333@1111111111", "2222222222"]  # the manager itself has no ads

    def read(customer, detail="campaign"):
        return client.post(f"{API}/sources/test", headers=me, json={"connector": "google_ads", "config": {
            "account": account, "customer": customer, "detail": detail}})

    shown = read("333-333-3333@111-111-1111").json()
    names = [c["name"] for c in shown["columns"]]
    first, second = (dict(zip(names, r)) for r in shown["rows"][:2])
    assert shown["row_count"] == 28  # both pages of the answer
    assert first["Cost"] == 25.5 and first["Conversions"] == 2.5 and second["Conversions"] == 0
    assert first["Campaign type"] == "Performance max" and second["Campaign"] == "Sale_2026" and first["Currency"] == "INR"
    assert google.asked_of("3333333333/googleAds:search")[-1][2]["login-customer-id"] == "1111111111"
    read("2222222222")
    assert "login-customer-id" not in google.asked_of("2222222222/googleAds:search")[-1][2]
    for detail, column, value in (("keyword", "Keyword", "PENS"), ("search_term", "Search term", "cheap pens"), ("device", "Device", "Mobile")):
        shown = read("2222222222", detail).json()
        assert dict(zip([c["name"] for c in shown["columns"]], shown["rows"][0]))[column] == value
    assert "10 digits" in read("12 OR 1=1").json()["detail"]

    google.answers["googleAds:search"] = (403, {"error": {"message": "The caller does not have permission", "details": [
        {"errors": [{"errorCode": {"authorizationError": "CLOUD_PROJECT_NOT_APPROVED_FOR_PRODUCTION"}, "message": "x"}]}]}})
    assert "Explorer access" in read("2222222222").json()["detail"]


def test_tag_manager_rows(client, google, me):
    account = sign_in(client, me, google, "tag_manager")["id"]
    rows = client.post(f"{API}/sources/test", headers=me, json={"connector": "tag_manager", "config": {
        "account": account, "container": "accounts/1/containers/2"}}).json()["rows"]
    assert rows[0][:5] == ["Tag", "Google tag", "Active", "GA4", "Initialization"]
    assert rows[1][:5] == ["Tag", "Google Ads: conversion", "Paused", "Lead", "Form sent"]
    assert rows[2][:5] == ["Tag", "Custom HTML", "No trigger", "Old", None]
    assert rows[3][1] == "Template from the gallery" and rows[5][1] == "Data layer variable"


def test_ended_access_is_repaired_by_signing_in_again(client, fake_db, google, me):
    account = sign_in(client, me, google, "search_console")["id"]
    source = client.post(f"{API}/sources", headers=me, json={"connector": "search_console", "config": {
        "account": account, "site": "sc-domain:example.com"}}).json()["source"]
    google.revoked = True
    google_account._tokens.clear()
    r = client.post(f"{API}/sources/{source['id']}/refresh", headers=me)
    assert r.status_code == 400 and "Sign in with Google again" in r.json()["detail"]
    assert client.get(f"{API}/sources/{source['id']}", headers=me).json()["preview"]["rows"]  # the old data still shows
    google.revoked = False
    assert sign_in(client, me, google, "search_console")["id"] == account
    assert client.post(f"{API}/sources/{source['id']}/refresh", headers=me).status_code == 200


def test_not_set_up(client, google, me, monkeypatch):
    monkeypatch.setattr(settings._base, "GOOGLE_OAUTH_CLIENT_SECRET", "")
    assert client.get(f"{API}/google/accounts", headers=me).json()["ready"] is False
    assert client.post(f"{API}/google/start", json={"connector": "ga4"}, headers=me).status_code == 400
    r = client.post(f"{API}/sources/test", json={"connector": "ga4", "config": {"property_id": "1"}}, headers=me)
    assert "Choose Sign in with Google first" in r.json()["detail"]
