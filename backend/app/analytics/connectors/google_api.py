"""Google Analytics 4, Search Console, Google Ads and Tag Manager. Read-only.

Two ways to connect: Sign in with Google (see google_account.py), or a service account key for
people who prefer one. A connector only says what to ask Google, and how to read the answer.
"""

from __future__ import annotations

import json
import re
import time
from datetime import date, timedelta
from urllib.parse import quote

import httpx
from jose import jwt

from app.analytics import google_account
from app.analytics.connectors.base import MAX_ROWS, ConfigField, Connector, Context, register
from app.analytics.types import AnalyticsError, Table, to_number

TOKEN_URL = "https://oauth2.googleapis.com/token"  # fixed: never taken from the pasted key
KEY_FIELD = ConfigField(
    "key", "Service account key (JSON)", "textarea", secret=True, required=False,
    help="Google Cloud > IAM > Service accounts > Keys > Add key > JSON. Paste the whole file.",
)
ACCOUNT_FIELD = ConfigField("account", "Google account", "google_account", required=False)
PERIODS = ConfigField("days", "Days to import", "select", default="90", options=[
    {"value": str(d), "label": f"Last {d} days"} for d in (28, 90, 180, 365)])


def _client() -> httpx.Client:
    return httpx.Client(timeout=60)


def _read_key(raw: str) -> dict:
    try:
        key = json.loads(raw)
        if isinstance(key, dict) and key.get("client_email") and key.get("private_key"):
            return key
    except ValueError:
        pass
    raise AnalyticsError("This is not a service account key. Paste the whole JSON file")


def _key_token(client: httpx.Client, raw_key: str, scope: str) -> str:
    key, now = _read_key(raw_key), int(time.time())
    try:
        assertion = jwt.encode(
            {"iss": key["client_email"], "scope": scope, "aud": TOKEN_URL, "iat": now, "exp": now + 3600},
            key["private_key"], algorithm="RS256",
        )
    except Exception:
        raise AnalyticsError("The private key in the service account file is damaged")
    return _send(client, "POST", TOKEN_URL, data={
        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion})["access_token"]


def _reason(body) -> str:
    """The most useful sentence in an error from Google."""
    if isinstance(body, list):  # some Google products wrap errors in a list
        body = body[0] if body else {}
    if not isinstance(body, dict):
        return "unknown problem"
    error = body.get("error")
    if not isinstance(error, dict):
        return str(body.get("error_description") or error)
    details = [d for d in error.get("details") or [] if isinstance(d, dict)]
    if re.search("NOT_APPROVED|ACTION_NOT_PERMITTED", json.dumps(details)):
        return ("the Google Cloud project may only read test accounts. In Google Cloud, open the Google Ads API "
                "Overview page and apply for Explorer access")
    deeper = [e["message"] for d in details for e in d.get("errors") or [] if isinstance(e, dict) and e.get("message")]
    return deeper[0] if deeper else str(error.get("message"))


def _send(client: httpx.Client, method: str, url: str, **kwargs) -> dict:
    try:
        response = client.request(method, url, **kwargs)
        body = response.json()
    except (httpx.HTTPError, ValueError):
        raise AnalyticsError("Google did not answer. Try again in a moment")
    if response.status_code >= 400:
        raise AnalyticsError(f"Google refused: {_reason(body)[:300]}")
    return body


class _Api:
    """An open connection to Google with the right permission."""

    def __init__(self, client: httpx.Client, token: str):
        self.client, self.headers = client, {"Authorization": f"Bearer {token}"}

    def get(self, url: str, **params) -> dict:
        return _send(self.client, "GET", url, headers=self.headers, params=params or None)

    def post(self, url: str, body: dict, headers: dict | None = None) -> dict:
        return _send(self.client, "POST", url, headers={**self.headers, **(headers or {})}, json=body)

    def every(self, url: str, key: str, **params) -> list[dict]:
        """All pages of a list. The limit only guards against an endless answer."""
        out, page = [], ""
        for _ in range(50):
            body = self.get(url, **params, **({"pageToken": page} if page else {}))
            out += body.get(key) or []
            page = body.get("nextPageToken")
            if not page:
                break
        return out


class GoogleConnector(Connector):
    category = "Google"
    scope = ""

    def clean(self, config: dict, ctx: Context) -> dict:
        out = super().clean(config, ctx)
        if out["account"]:
            google_account.find(ctx.db, ctx.user_id, out["account"])  # only the customer's own
            out["key"] = ""
        elif out["key"]:
            _read_key(out["key"])
        else:
            raise AnalyticsError("Choose Sign in with Google first")
        return out

    def fetch(self, config: dict, ctx: Context) -> Table:
        with _client() as client:
            return self.read(self._open(client, config, ctx), config)

    def choices(self, account_id: str, ctx: Context) -> list[dict]:
        """What this Google account can see, as {"value", "label"}."""
        with _client() as client:
            return self.look(self._open(client, {"account": account_id}, ctx))

    def _open(self, client: httpx.Client, config: dict, ctx: Context) -> _Api:
        if config.get("account"):
            return _Api(client, google_account.access_token(ctx.db, ctx.user_id, config["account"], self.scope))
        return _Api(client, _key_token(client, config["key"], self.scope))

    def read(self, api: _Api, config: dict) -> Table:
        raise NotImplementedError

    def look(self, api: _Api) -> list[dict]:
        raise NotImplementedError

    def view(self, ctx: Context) -> dict:
        return {**super().view(ctx), "scope": self.scope}


@register
class Analytics4Connector(GoogleConnector):
    id = "ga4"
    name = "Google Analytics"
    description = "Visits to your website (GA4): sessions, views and key events by channel, country, device or page."
    scope = "https://www.googleapis.com/auth/analytics.readonly"
    config_fields = [
        ACCOUNT_FIELD, KEY_FIELD,
        ConfigField("property_id", "Property", lookup=True,
                    help="The property ID has only numbers. Google Analytics > Admin > Property settings"),
        ConfigField("detail", "Detail", "select", default="channel", options=[
            {"value": "channel", "label": "By day, channel and device"},
            {"value": "country", "label": "By day, country and device"},
            {"value": "page", "label": "By day and landing page"}]),
        PERIODS,
    ]
    _details = {
        "channel": [("date", "Date"), ("sessionDefaultChannelGroup", "Channel"), ("deviceCategory", "Device")],
        "country": [("date", "Date"), ("country", "Country"), ("deviceCategory", "Device")],
        "page": [("date", "Date"), ("landingPage", "Landing page")],
    }
    # Only numbers that can be added up. "Users" cannot: one person would count on every row
    _metrics = [("sessions", "Sessions"), ("engagedSessions", "Engaged sessions"),
                ("screenPageViews", "Views"), ("keyEvents", "Key events")]

    def clean(self, config: dict, ctx: Context) -> dict:
        out = super().clean(config, ctx)
        if not str(out["property_id"]).isdigit():
            raise AnalyticsError("The property ID has only numbers, for example 123456789")
        return out

    def look(self, api: _Api) -> list[dict]:
        found = api.every("https://analyticsadmin.googleapis.com/v1beta/accountSummaries", "accountSummaries", pageSize=200)
        return [{"value": p["property"].split("/")[-1], "label": f"{p.get('displayName')} ({a.get('displayName')})"}
                for a in found for p in a.get("propertySummaries") or []]

    def read(self, api: _Api, config: dict) -> Table:
        dimensions = self._details[config["detail"]]
        body = api.post(f"https://analyticsdata.googleapis.com/v1beta/properties/{config['property_id']}:runReport", {
            "dateRanges": [{"startDate": f"{config['days']}daysAgo", "endDate": "today"}],
            "dimensions": [{"name": d} for d, _ in dimensions],
            "metrics": [{"name": m} for m, _ in self._metrics],
            "limit": str(MAX_ROWS)})
        rows = []
        for r in body.get("rows") or []:
            day, *rest = [d["value"] for d in r["dimensionValues"]]
            rows.append([f"{day[:4]}-{day[4:6]}-{day[6:8]}", *rest, *[to_number(m["value"]) for m in r["metricValues"]]])
        labels = [label for _, label in dimensions]
        metrics = [label for _, label in self._metrics]
        return Table(
            labels + metrics, rows,
            types={"Date": "date", **{x: "text" for x in labels[1:]}, **{m: "number" for m in metrics}},
            calculated=[{"name": "Engagement rate", "formula": "SUM([Engaged sessions]) / SUM(Sessions)", "format": "percent"}],
            truncated=int(body.get("rowCount") or 0) > len(rows),
        )


@register
class GoogleAdsConnector(GoogleConnector):
    id = "google_ads"
    name = "Google Ads"
    description = "What your ads cost and bring in: clicks, cost and conversions by campaign, keyword, search term or device."
    scope = "https://www.googleapis.com/auth/adwords"
    base = "https://googleads.googleapis.com/v26"
    config_fields = [
        ACCOUNT_FIELD, KEY_FIELD,
        ConfigField("customer", "Ads account", lookup=True,
                    help="The number at the top right of Google Ads: 123-456-7890. Through a manager account: 123-456-7890@MANAGER-NUMBER"),
        ConfigField("detail", "Detail", "select", default="campaign", options=[
            {"value": "campaign", "label": "By day and campaign"},
            {"value": "device", "label": "By day, campaign and device"},
            {"value": "keyword", "label": "By day and keyword"},
            {"value": "search_term", "label": "By day and search term"}]),
        PERIODS,
    ]
    # detail -> (table at Google, [(column, field at Google)])
    _details = {
        "campaign": ("campaign", [("Campaign", "campaign.name"), ("Campaign type", "campaign.advertising_channel_type"),
                                  ("Status", "campaign.status")]),
        "device": ("campaign", [("Campaign", "campaign.name"), ("Device", "segments.device")]),
        "keyword": ("keyword_view", [("Keyword", "ad_group_criterion.keyword.text"), ("Campaign", "campaign.name"),
                                     ("Ad group", "ad_group.name"), ("Match type", "ad_group_criterion.keyword.match_type")]),
        "search_term": ("search_term_view", [("Search term", "search_term_view.search_term"), ("Campaign", "campaign.name"),
                                             ("Ad group", "ad_group.name")]),
    }
    _metrics = [("Impressions", "metrics.impressions"), ("Clicks", "metrics.clicks"), ("Cost", "metrics.cost_micros"),
                ("Conversions", "metrics.conversions"), ("Conversion value", "metrics.conversions_value")]

    @staticmethod
    def _split(value: str) -> tuple[str, str]:
        customer, _, manager = re.sub(r"[\s-]", "", str(value)).partition("@")
        if not re.fullmatch(r"\d{10}", customer) or (manager and not re.fullmatch(r"\d{10}", manager)):
            raise AnalyticsError("The Ads account has 10 digits, for example 123-456-7890")
        return customer, manager

    def clean(self, config: dict, ctx: Context) -> dict:
        out = super().clean(config, ctx)
        customer, manager = self._split(out["customer"])
        out["customer"] = f"{customer}@{manager}" if manager else customer
        return out

    def _search(self, api: _Api, customer: str, manager: str, query: str, most: int = MAX_ROWS) -> tuple[list[dict], bool]:
        """(rows, whether Google has more)"""
        rows, page = [], ""
        while True:
            body = api.post(f"{self.base}/customers/{customer}/googleAds:search",
                            {"query": query, **({"pageToken": page} if page else {})},
                            {"login-customer-id": manager} if manager else None)
            rows += body.get("results") or []
            page = body.get("nextPageToken")
            if not page or len(rows) >= most:
                return rows[:most], bool(page) or len(rows) > most

    def look(self, api: _Api) -> list[dict]:
        found, problem = {}, None
        for name in (api.get(f"{self.base}/customers:listAccessibleCustomers").get("resourceNames") or [])[:30]:
            root = name.split("/")[-1]
            try:  # a manager account lists the accounts below it, a normal account lists itself
                rows, _ = self._search(api, root, root, (
                    "SELECT customer_client.id, customer_client.descriptive_name, customer_client.manager "
                    "FROM customer_client WHERE customer_client.status = 'ENABLED'"), 2000)
            except AnalyticsError as error:  # for example a closed account: the others still work
                problem = error
                continue
            for c in (r["customerClient"] for r in rows):
                number = str(c["id"])
                if not c.get("manager") and (number not in found or number == root):
                    label = f"{number[:3]}-{number[3:6]}-{number[6:]}"
                    found[number] = {"value": number if number == root else f"{number}@{root}",
                                     "label": f"{c['descriptiveName']} ({label})" if c.get("descriptiveName") else label}
        if problem and not found:
            raise problem
        return sorted(found.values(), key=lambda c: c["label"].lower())

    @staticmethod
    def _pick(row: dict, path: str):
        for part in path.split("."):
            part = re.sub(r"_(\w)", lambda m: m.group(1).upper(), part)  # Google answers in camelCase
            row = row.get(part) if isinstance(row, dict) else None
        return row

    def _text(self, row: dict, path: str) -> str | None:
        value = self._pick(row, path)
        # Google writes choices as PERFORMANCE_MAX. Names and search terms stay as they are
        choice = path.rsplit(".", 1)[-1] in ("status", "device", "match_type", "advertising_channel_type")
        return value.replace("_", " ").capitalize() if choice and isinstance(value, str) else value

    def _number(self, row: dict, path: str) -> float:
        value = to_number(self._pick(row, path) or 0) or 0
        return value / 1_000_000 if path.endswith("_micros") else value

    def read(self, api: _Api, config: dict) -> Table:
        table, columns = self._details[config["detail"]]
        columns = [("Date", "segments.date"), *columns, ("Currency", "customer.currency_code")]
        today = date.today()
        since = today - timedelta(days=int(config["days"]))
        results, more = self._search(api, *self._split(config["customer"]), (
            f"SELECT {', '.join(f for _, f in columns + self._metrics)} FROM {table} "
            f"WHERE segments.date BETWEEN '{since}' AND '{today}' ORDER BY segments.date DESC"))
        names = [n for n, _ in columns]
        return Table(
            names + [n for n, _ in self._metrics],
            [[*[self._text(r, f) for _, f in columns], *[self._number(r, f) for _, f in self._metrics]] for r in results],
            types={**{n: "text" for n in names}, "Date": "date", **{n: "number" for n, _ in self._metrics}},
            calculated=[
                {"name": "Click rate", "formula": "SUM(Clicks) / SUM(Impressions)", "format": "percent"},
                {"name": "Cost per click", "formula": "SUM(Cost) / SUM(Clicks)"},
                {"name": "Cost per conversion", "formula": "SUM(Cost) / SUM(Conversions)"},
                {"name": "Value per cost", "formula": "SUM([Conversion value]) / SUM(Cost)"},
            ],
            truncated=more,
        )


@register
class SearchConsoleConnector(GoogleConnector):
    id = "search_console"
    name = "Google Search Console"
    description = "How you appear in Google Search: clicks, impressions and positions by query, page, country and device."
    scope = "https://www.googleapis.com/auth/webmasters.readonly"
    config_fields = [
        ACCOUNT_FIELD, KEY_FIELD,
        ConfigField("site", "Property", lookup=True,
                    help="Exactly as in Search Console: https://example.com/ or sc-domain:example.com"),
        ConfigField("detail", "Detail", "select", default="query", options=[
            {"value": "query", "label": "By day and search query"},
            {"value": "page", "label": "By day and page"},
            {"value": "country", "label": "By day, country and device"}]),
        PERIODS,
    ]
    _details = {"query": ["date", "query"], "page": ["date", "page"], "country": ["date", "country", "device"]}

    def look(self, api: _Api) -> list[dict]:
        sites = api.get("https://www.googleapis.com/webmasters/v3/sites").get("siteEntry") or []
        return [{"value": s["siteUrl"], "label": s["siteUrl"].replace("sc-domain:", "")}
                for s in sites if s.get("permissionLevel") != "siteUnverifiedUser"]

    def read(self, api: _Api, config: dict) -> Table:
        dimensions = self._details[config["detail"]]
        url = f"https://www.googleapis.com/webmasters/v3/sites/{quote(config['site'], safe='')}/searchAnalytics/query"
        today = date.today()
        rows: list[list] = []
        while len(rows) < MAX_ROWS:
            body = api.post(url, {
                "startDate": (today - timedelta(days=int(config["days"]))).isoformat(),
                "endDate": today.isoformat(), "dimensions": dimensions,
                "rowLimit": 25_000, "startRow": len(rows)})
            batch = body.get("rows") or []
            rows += [[*r["keys"], r.get("clicks", 0), r.get("impressions", 0), r.get("position")] for r in batch]
            if len(batch) < 25_000:
                break
        return Table(
            [d.capitalize() for d in dimensions] + ["Clicks", "Impressions", "Position"], rows[:MAX_ROWS],
            types={"Date": "date", **{d.capitalize(): "text" for d in dimensions[1:]},
                   "Clicks": "number", "Impressions": "number", "Position": "number"},
            aggs={"Position": "avg"},
            calculated=[
                {"name": "Click rate", "formula": "SUM(Clicks) / SUM(Impressions)", "format": "percent"},
                {"name": "Average position", "formula": "SUM(Position * Impressions) / SUM(Impressions)"},
            ],
            truncated=len(rows) >= MAX_ROWS,
        )


# Google's short codes for the most used tags, triggers and variables
_TYPES = {
    "googtag": "Google tag", "gaawc": "Google Analytics: configuration", "gaawe": "Google Analytics: event",
    "ua": "Universal Analytics (old)", "awct": "Google Ads: conversion", "sp": "Google Ads: remarketing",
    "gclidw": "Conversion linker", "flc": "Floodlight counter", "html": "Custom HTML", "img": "Custom image",
    "pageview": "Page view", "domReady": "DOM ready", "windowLoaded": "Window loaded", "click": "Click",
    "linkClick": "Link click", "formSubmission": "Form submission", "customEvent": "Custom event", "timer": "Timer",
    "scrollDepth": "Scroll depth", "elementVisibility": "Element visibility", "youTubeVideo": "YouTube video",
    "historyChange": "History change", "jsError": "JavaScript error", "init": "Initialization",
    "consentInit": "Consent initialization", "triggerGroup": "Trigger group", "c": "Constant", "v": "Data layer variable",
    "jsm": "Custom JavaScript", "j": "JavaScript variable", "k": "Cookie", "u": "URL", "d": "DOM element",
    "aev": "Auto-event variable", "smm": "Lookup table", "remm": "Regex table", "gas": "Google Analytics settings",
}
_BUILT_IN_TRIGGERS = {"2147479553": "All pages", "2147479572": "Consent initialization", "2147479573": "Initialization"}


@register
class TagManagerConnector(GoogleConnector):
    id = "tag_manager"
    name = "Google Tag Manager"
    description = "The tags, triggers and variables that are live on your website, and what is paused or has no trigger."
    scope = "https://www.googleapis.com/auth/tagmanager.readonly"
    base = "https://tagmanager.googleapis.com/tagmanager/v2"
    config_fields = [
        ACCOUNT_FIELD, KEY_FIELD,
        ConfigField("container", "Container", lookup=True,
                    help="From the address bar of Tag Manager: accounts/123/containers/456"),
    ]

    def clean(self, config: dict, ctx: Context) -> dict:
        out = super().clean(config, ctx)
        if not re.fullmatch(r"accounts/\d+/containers/\d+", out["container"]):
            raise AnalyticsError("The container looks like accounts/123/containers/456")
        return out

    def look(self, api: _Api) -> list[dict]:
        return [{"value": c["path"], "label": f"{c.get('name')} ({c.get('publicId')})"}
                for a in api.every(f"{self.base}/accounts", "account")
                for c in api.every(f"{self.base}/{a['path']}/containers", "container")]

    def read(self, api: _Api, config: dict) -> Table:
        live = api.get(f"{self.base}/{config['container']}/versions:live")
        triggers = {**_BUILT_IN_TRIGGERS, **{t["triggerId"]: t.get("name") for t in live.get("trigger") or []}}
        version = live.get("name") or f"Version {live.get('containerVersionId')}"
        rows = []
        for kind, key in (("Tag", "tag"), ("Trigger", "trigger"), ("Variable", "variable")):
            for item in live.get(key) or []:
                fires = [triggers.get(t) or f"Trigger {t}" for t in item.get("firingTriggerId") or []]
                status = "Paused" if item.get("paused") else "No trigger" if kind == "Tag" and not fires else "Active"
                code = item.get("type") or ""
                name = _TYPES.get(code) or ("Template from the gallery" if code.startswith("cvt_") else code)
                rows.append([kind, name, status, item.get("name"), ", ".join(fires) or None, version])
        columns = ["Kind", "Type", "Status", "Name", "Fires on", "Live version"]
        return Table(columns, rows, types={c: "text" for c in columns})
