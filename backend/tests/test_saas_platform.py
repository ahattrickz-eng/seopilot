"""Comprehensive Integration, Concurrency, Security & Regression Tests for SEOPilot SaaS Improvements.

Covers Module 8 scenarios:
1. Subscription & Pricing Limits (Basic, Professional, Business)
2. Atomic Credit Management (deduction, refund on failure, negative prevention, concurrency, idempotency)
3. Private Developer Dashboard RBAC & Real Database Telemetry
4. Free WordPress Plugin Flow (no login / no API key / rate limit / SSRF guard)
5. Premium WordPress Plugin Flow (Professional & Business API key auth, AI endpoints, credit deductions)
6. Security Tests (invalid/revoked/expired/domain-mismatched keys, expired subscription, Basic AI block, 402 insufficient credits, normal user 403 on developer APIs, 429 rate limits)
7. Regression Tests (auth, websites, crawler, SEO reports/issues/pages, fixes, report history)
"""

from concurrent.futures import ThreadPoolExecutor
import copy
from datetime import datetime, timedelta, timezone
import re
import threading
from types import SimpleNamespace
from unittest.mock import patch

from app.database.ids import ObjectId
from fastapi.testclient import TestClient
from app.database.ids import ReturnDocument
from app.database.ids import DuplicateKeyError
import pytest

from app.config.settings import settings
from app.main import app
from app.services.rate_limiter import rate_limiter


# ---------------------------------------------------------------------------
# Thread-Safe In-Memory Database Double (supports atomic find_one_and_update,
# $gte, $in, $nin, $inc, $set, $setOnInsert, $or, $and, $regex, aggregate,
# distinct, sort, skip, limit, unique indexes).
# ---------------------------------------------------------------------------

def _get_nested(doc: dict, dotted_key: str):
    cur = doc
    for part in dotted_key.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def _set_nested(doc: dict, dotted_key: str, value):
    parts = dotted_key.split(".")
    cur = doc
    for part in parts[:-1]:
        if part not in cur or not isinstance(cur[part], dict):
            cur[part] = {}
        cur = cur[part]
    cur[parts[-1]] = copy.deepcopy(value)


def _inc_nested(doc: dict, dotted_key: str, delta):
    parts = dotted_key.split(".")
    cur = doc
    for part in parts[:-1]:
        if part not in cur or not isinstance(cur[part], dict):
            cur[part] = {}
        cur = cur[part]
    cur[parts[-1]] = (cur.get(parts[-1]) or 0) + delta


def _match_query(doc: dict, query: dict) -> bool:
    if not query:
        return True
    for k, cond in query.items():
        if k == "$and":
            if not all(_match_query(doc, sub) for sub in cond):
                return False
            continue
        if k == "$or":
            if not any(_match_query(doc, sub) for sub in cond):
                return False
            continue

        val = _get_nested(doc, k)
        if isinstance(cond, dict):
            for op, target in cond.items():
                if op == "$gte":
                    if val is None or val < target:
                        return False
                elif op == "$lte":
                    if val is None or val > target:
                        return False
                elif op == "$gt":
                    if val is None or val <= target:
                        return False
                elif op == "$lt":
                    if val is None or val >= target:
                        return False
                elif op == "$in":
                    if val not in target:
                        return False
                elif op == "$nin":
                    if val in target:
                        return False
                elif op == "$regex":
                    flags = re.IGNORECASE if "i" in str(cond.get("$options", "")) else 0
                    if val is None or not re.search(target, str(val), flags):
                        return False
                elif op == "$options":
                    continue
                elif op == "$type":
                    if target == "string" and not isinstance(val, str):
                        return False
        else:
            if val != cond:
                return False
    return True


class FakeCursor:
    def __init__(self, docs: list[dict]):
        self._docs = docs

    def sort(self, key_or_list, direction=1):
        if isinstance(key_or_list, str):
            specs = [(key_or_list, direction)]
        else:
            specs = list(key_or_list)

        result = list(self._docs)
        for field, order in reversed(specs):
            def _sort_key(d, f=field):
                v = _get_nested(d, f)
                if v is None:
                    return (0, "")
                if isinstance(v, datetime):
                    ts = v.replace(tzinfo=timezone.utc) if v.tzinfo is None else v
                    return (1, ts.timestamp())
                return (1, v)
            result.sort(key=_sort_key, reverse=(order == -1))
        self._docs = result
        return self

    def skip(self, n: int):
        self._docs = self._docs[n:]
        return self

    def limit(self, n: int):
        self._docs = self._docs[:n]
        return self

    def __iter__(self):
        return iter(self._docs)


class FakeCollection:
    def __init__(self, name: str):
        self.name = name
        self._docs: list[dict] = []
        self._lock = threading.RLock()

    def create_index(self, *args, **kwargs):
        return "ok"

    def _apply_update(self, doc: dict, update: dict, is_insert: bool = False):
        if "$set" in update:
            for k, v in update["$set"].items():
                _set_nested(doc, k, v)
        if "$inc" in update:
            for k, v in update["$inc"].items():
                _inc_nested(doc, k, v)
        if is_insert and "$setOnInsert" in update:
            for k, v in update["$setOnInsert"].items():
                _set_nested(doc, k, v)

    def insert_one(self, doc: dict):
        with self._lock:
            new_doc = copy.deepcopy(doc)
            if "_id" not in new_doc:
                new_doc["_id"] = ObjectId()
            # Enforce idempotency uniqueness for credit_transactions
            if self.name == "credit_transactions" and isinstance(new_doc.get("idempotency_key"), str):
                for existing in self._docs:
                    if (
                        existing.get("user_id") == new_doc.get("user_id")
                        and existing.get("idempotency_key") == new_doc.get("idempotency_key")
                    ):
                        raise DuplicateKeyError("Duplicate idempotency_key")
            self._docs.append(new_doc)
            return SimpleNamespace(inserted_id=new_doc["_id"])

    def insert_many(self, docs: list[dict]):
        ids = []
        for d in docs:
            ids.append(self.insert_one(d).inserted_id)
        return SimpleNamespace(inserted_ids=ids)

    def find_one(self, query: dict | None = None, projection=None, sort=None):
        with self._lock:
            matches = [copy.deepcopy(d) for d in self._docs if _match_query(d, query or {})]
            if sort:
                matches = list(FakeCursor(matches).sort(sort))
            return matches[0] if matches else None

    def find(self, query: dict | None = None, projection=None):
        with self._lock:
            matches = [copy.deepcopy(d) for d in self._docs if _match_query(d, query or {})]
            return FakeCursor(matches)

    def count_documents(self, query: dict | None = None) -> int:
        with self._lock:
            return sum(1 for d in self._docs if _match_query(d, query or {}))

    def update_one(self, query: dict, update: dict, upsert: bool = False):
        with self._lock:
            for d in self._docs:
                if _match_query(d, query):
                    self._apply_update(d, update, is_insert=False)
                    return SimpleNamespace(modified_count=1, matched_count=1)
            if upsert:
                new_doc = {"_id": ObjectId()}
                for k, v in query.items():
                    if not k.startswith("$") and not isinstance(v, dict):
                        _set_nested(new_doc, k, v)
                self._apply_update(new_doc, update, is_insert=True)
                self._docs.append(new_doc)
                return SimpleNamespace(modified_count=1, matched_count=0)
            return SimpleNamespace(modified_count=0, matched_count=0)

    def update_many(self, query: dict, update: dict):
        with self._lock:
            cnt = 0
            for d in self._docs:
                if _match_query(d, query):
                    self._apply_update(d, update, is_insert=False)
                    cnt += 1
            return SimpleNamespace(modified_count=cnt)

    def find_one_and_update(self, query: dict, update: dict, return_document=ReturnDocument.BEFORE):
        with self._lock:
            for d in self._docs:
                if _match_query(d, query):
                    before = copy.deepcopy(d)
                    self._apply_update(d, update, is_insert=False)
                    after = copy.deepcopy(d)
                    return after if return_document == ReturnDocument.AFTER else before
            return None

    def delete_one(self, query: dict):
        with self._lock:
            for idx, d in enumerate(self._docs):
                if _match_query(d, query):
                    self._docs.pop(idx)
                    return SimpleNamespace(deleted_count=1)
            return SimpleNamespace(deleted_count=0)

    def delete_many(self, query: dict):
        with self._lock:
            before = len(self._docs)
            self._docs = [d for d in self._docs if not _match_query(d, query)]
            return SimpleNamespace(deleted_count=before - len(self._docs))

    def distinct(self, field: str, query: dict | None = None):
        with self._lock:
            vals = []
            seen = set()
            for d in self._docs:
                if _match_query(d, query or {}):
                    v = _get_nested(d, field)
                    if v is not None and v not in seen:
                        seen.add(v)
                        vals.append(v)
            return vals

    def aggregate(self, pipeline: list[dict]):
        with self._lock:
            docs = [copy.deepcopy(d) for d in self._docs]
            for stage in pipeline:
                if "$match" in stage:
                    docs = [d for d in docs if _match_query(d, stage["$match"])]
                elif "$group" in stage:
                    spec = stage["$group"]
                    id_expr = spec["_id"]
                    groups: dict = {}
                    for d in docs:
                        if isinstance(id_expr, str) and id_expr.startswith("$"):
                            gkey = _get_nested(d, id_expr[1:])
                            gkey_hash = gkey
                        elif isinstance(id_expr, dict):
                            gkey = {k: _get_nested(d, v[1:]) for k, v in id_expr.items()}
                            gkey_hash = tuple(sorted(gkey.items()))
                        else:
                            gkey = id_expr
                            gkey_hash = id_expr

                        if gkey_hash not in groups:
                            row = {"_id": gkey}
                            for out_k in spec:
                                if out_k != "_id":
                                    row[out_k] = 0
                            groups[gkey_hash] = row

                        for out_k, op_expr in spec.items():
                            if out_k == "_id":
                                continue
                            if "$sum" in op_expr:
                                sval = op_expr["$sum"]
                                if isinstance(sval, int):
                                    groups[gkey_hash][out_k] += sval
                                elif isinstance(sval, str) and sval.startswith("$"):
                                    groups[gkey_hash][out_k] += int(_get_nested(d, sval[1:]) or 0)
                    docs = list(groups.values())
                elif "$sort" in stage:
                    for field, order in reversed(list(stage["$sort"].items())):
                        docs.sort(key=lambda r, f=field: r.get(f, 0), reverse=(order == -1))
            return docs


class FakeDatabase:
    def __init__(self):
        self._collections: dict[str, FakeCollection] = {}

    def __getattr__(self, name: str) -> FakeCollection:
        if name not in self._collections:
            self._collections[name] = FakeCollection(name)
        return self._collections[name]

    def __getitem__(self, name: str) -> FakeCollection:
        return self.__getattr__(name)


# ---------------------------------------------------------------------------
# Sample Deterministic SEO Audit Payload (replaces external network crawl)
# ---------------------------------------------------------------------------

FAKE_AUDIT_RESULT = {
    "score": 78,
    "grade": "B",
    "category_scores": {"on_page": 80, "technical": 75, "image": 70, "link": 85},
    "pages_scanned": 3,
    "crawl_stats": {"discovered_urls": 3, "crawled_urls": 3, "failed_urls": 0, "pending_urls": 0},
    "issues": [
        {
            "title": "Missing meta description",
            "category": "On-Page SEO",
            "severity": "High",
            "scope": "page",
            "page_url": "https://example.com/",
            "affected_pages": ["https://example.com/"],
            "affected_count": 1,
            "affected_pages_count": 1,
            "total_occurrences": 1,
            "explanation": "Homepage has no meta description.",
            "suggested_fix": "Add a concise 140-character meta description.",
        }
    ],
    "page_analyses": [
        {
            "url": "https://example.com/",
            "title": "Example Home",
            "status_code": 200,
            "score": 78,
            "meta_description_length": 0,
            "ttfb_ms": 120,
            "issue_count": 1,
        }
    ],
    "recommended_improvements": [],
    "summary": {
        "total_issues": 1,
        "critical": 0,
        "high": 1,
        "medium": 0,
        "low": 0,
        "info": 0,
        "internal_links": 10,
        "external_links": 2,
        "avg_ttfb_ms": 120,
        "median_ttfb_ms": 120,
    },
    "on_page_seo": {"score": 78, "grade": "B", "category_scores": {"on_page": 80}},
    "off_page_seo": {"score": 65, "issues": []},
}


@pytest.fixture
def fake_db():
    return FakeDatabase()


@pytest.fixture
def client(fake_db, monkeypatch):
    rate_limiter.reset()
    # Most tests register and use the token straight away; OTP flow has its own test
    from app.config.settings import settings as app_settings
    monkeypatch.setattr(app_settings._base, "EMAIL_VERIFICATION_REQUIRED", False)
    # Patch database connection hooks everywhere
    import sys
    import app.database.connection as db_conn
    import app.main as main_mod
    monkeypatch.setattr(db_conn, "database", fake_db)
    monkeypatch.setattr(db_conn, "get_database", lambda: fake_db)
    monkeypatch.setattr(db_conn, "connect_to_database", lambda: fake_db)
    monkeypatch.setattr(db_conn, "close_database_connection", lambda: None)
    monkeypatch.setattr(main_mod, "connect_to_database", lambda: fake_db)
    monkeypatch.setattr(main_mod, "close_database_connection", lambda: None)
    # Every app module that imported get_database at load time
    for mod_name, mod in list(sys.modules.items()):
        if mod_name.startswith("app.") and mod is not None and hasattr(mod, "get_database"):
            monkeypatch.setattr(mod, "get_database", lambda: fake_db)

    for module_path in [
        "app.authentication.dependencies",
        "app.routers.auth_routes",
        "app.routers.website_routes",
        "app.routers.crawler_routes",
        "app.routers.seo_routes",
        "app.routers.ai_routes",
        "app.routers.fix_routes",
        "app.routers.report_routes",
        "app.routers.subscription_routes",
        "app.routers.credit_routes",
        "app.routers.api_key_routes",
        "app.routers.admin_routes",
        "app.routers.wordpress_routes",
        "app.services.activity_log_service",
        "app.services.api_key_service",
        "app.services.crawl_job_manager",
    ]:
        mod = __import__(module_path, fromlist=["get_database"])
        if hasattr(mod, "get_database"):
            monkeypatch.setattr(mod, "get_database", lambda: fake_db)

    # Patch external network dependencies cleanly
    monkeypatch.setattr("app.routers.crawler_routes.run_seo_analysis", lambda **kwargs: copy.deepcopy(FAKE_AUDIT_RESULT))
    monkeypatch.setattr("app.routers.wordpress_routes.run_seo_analysis", lambda **kwargs: copy.deepcopy(FAKE_AUDIT_RESULT))
    monkeypatch.setattr("app.routers.wordpress_routes.is_safe_public_url", lambda url: url.startswith("https://") and "localhost" not in url and "127.0.0.1" not in url)

    with TestClient(app) as tc:
        yield tc


def _register_and_headers(client: TestClient, name: str, email: str, password: str = "Password123!"):
    resp = client.post("/api/auth/register", json={"name": name, "email": email, "password": password})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    return data, {"Authorization": f"Bearer {data['access_token']}"}


# ===========================================================================
# 1. SUBSCRIPTION LIMITS & PRICING TESTS
# ===========================================================================

def test_basic_plan_limits_and_ai_block(client):
    reg, headers = _register_and_headers(client, "Basic User", "basic@example.com")
    assert reg["user"]["role"] == "user"
    assert reg["user"]["subscription"]["plan"] == "basic"
    assert reg["user"]["credits"]["remaining"] == 0

    # Plans endpoint is public and lists Basic, Professional (100), Business (500)
    plans_res = client.get("/api/subscription/plans")
    assert plans_res.status_code == 200
    plans = {p["id"]: p for p in plans_res.json()["plans"]}
    assert plans["basic"]["max_websites"] == 2
    assert plans["basic"]["max_reports"] == 2
    assert plans["professional"]["initial_credits"] == 100
    assert plans["business"]["initial_credits"] == 500

    # Basic user can register max 2 websites
    w1 = client.post("/api/websites/", json={"url": "https://site1.example.com"}, headers=headers)
    w2 = client.post("/api/websites/", json={"url": "https://site2.example.com"}, headers=headers)
    w3 = client.post("/api/websites/", json={"url": "https://site3.example.com"}, headers=headers)
    assert w1.status_code == 200
    assert w2.status_code == 200
    assert w3.status_code == 403
    assert "Website limit reached" in w3.json()["detail"]

    site1_id = w1.json()["website"]["id"]

    # Basic user can generate max 2 SEO reports
    r1 = client.post("/api/crawler/start", json={"website_id": site1_id, "async_mode": False}, headers=headers)
    r2 = client.post("/api/crawler/start", json={"website_id": site1_id, "async_mode": False}, headers=headers)
    r3 = client.post("/api/crawler/start", json={"website_id": site1_id, "async_mode": False}, headers=headers)
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r3.status_code == 403
    assert "report limit reached" in r3.json()["detail"].lower()

    # Basic user MUST NOT access AI APIs
    ai_rec = client.post("/api/ai/recommendations", json={"website_id": site1_id}, headers=headers)
    ai_solve = client.post("/api/ai/solve", json={"website_id": site1_id}, headers=headers)
    assert ai_rec.status_code == 403
    assert ai_solve.status_code == 403


# ===========================================================================
# 2. CREDIT MANAGEMENT: DEDUCTION, REFUND ON FAILURE, IDEMPOTENCY, CONCURRENCY
# ===========================================================================

def test_credit_deduction_refund_idempotency_and_concurrency(client, fake_db):
    reg, headers = _register_and_headers(client, "Pro User", "pro@example.com")
    user_id = reg["user"]["id"]

    # Upgrade to Professional -> receives 100 credits
    up = client.post("/api/subscription/upgrade", json={"plan": "professional", "billing_cycle": "monthly"}, headers=headers)
    assert up.status_code == 200
    assert up.json()["credits"]["remaining"] == 100

    # Add website & create report
    w = client.post("/api/websites/", json={"url": "https://prosite.example.com"}, headers=headers)
    site_id = w.json()["website"]["id"]
    client.post("/api/crawler/start", json={"website_id": site_id, "async_mode": False}, headers=headers)

    # 2a. Successful AI call deducts configured credits (5)
    with patch("app.routers.ai_routes.generate_recommendations", return_value={"recommendations": [{"title": "Add meta"}]}):
        res = client.post(
            "/api/ai/recommendations",
            json={"website_id": site_id},
            headers={**headers, "X-Idempotency-Key": "req-idem-001"},
        )
        assert res.status_code == 200
        assert res.json()["credits_deducted"] == settings.CREDIT_COST_AI_RECOMMENDATIONS
        assert res.json()["credits_remaining"] == 100 - settings.CREDIT_COST_AI_RECOMMENDATIONS

        # 2b. Duplicate request with same idempotency key is prevented (409) & does NOT double deduct
        dup = client.post(
            "/api/ai/recommendations",
            json={"website_id": site_id},
            headers={**headers, "X-Idempotency-Key": "req-idem-001"},
        )
        assert dup.status_code == 409

    bal = client.get("/api/credits/balance", headers=headers).json()
    assert bal["remaining_credits"] == 95

    # 2c. Failed AI operation MUST NOT deduct net credits (refunded automatically)
    with patch("app.routers.ai_routes.generate_recommendations", side_effect=RuntimeError("Gemini timeout")):
        fail_res = client.post("/api/ai/recommendations", json={"website_id": site_id}, headers=headers)
        assert fail_res.status_code == 502

    bal_after_fail = client.get("/api/credits/balance", headers=headers).json()
    assert bal_after_fail["remaining_credits"] == 95
    assert bal_after_fail["used_credits"] == 5

    # 2d. Insufficient credits blocks operation (402) and prevents negative balance
    fake_db.users.update_one({"_id": ObjectId(user_id)}, {"$set": {"credits.remaining": 3}})
    with patch("app.routers.ai_routes.generate_recommendations", return_value={"recommendations": []}):
        low_res = client.post("/api/ai/recommendations", json={"website_id": site_id}, headers=headers)
        assert low_res.status_code == 402
    assert client.get("/api/credits/balance", headers=headers).json()["remaining_credits"] == 3

    # 2e. Atomic concurrency guard: set balance to 15 (cost=5 -> max 3 successes), fire 8 concurrent requests
    fake_db.users.update_one({"_id": ObjectId(user_id)}, {"$set": {"credits.remaining": 15, "credits.used": 85}})
    with patch("app.routers.ai_routes.generate_recommendations", return_value={"recommendations": [{"title": "Fix"}]}):
        def _hit(_):
            return client.post("/api/ai/recommendations", json={"website_id": site_id}, headers=headers).status_code

        with ThreadPoolExecutor(max_workers=8) as pool:
            statuses = list(pool.map(_hit, range(8)))

    assert statuses.count(200) == 3
    assert statuses.count(402) == 5
    final_bal = client.get("/api/credits/balance", headers=headers).json()
    assert final_bal["remaining_credits"] == 0  # Never negative!

    # 2f. Verify complete credit transaction history fields
    hist = client.get("/api/credits/history", headers=headers).json()
    assert hist["total"] >= 4
    sample = hist["transactions"][0]
    for required_field in ["user_id", "operation_name", "credits_before", "credits_deducted", "credits_after", "status", "created_at"]:
        assert required_field in sample


# ===========================================================================
# 3. FREE WORDPRESS USER FLOW (NO LOGIN / NO API KEY / RATE LIMIT / SECURITY)
# ===========================================================================

def test_free_wordpress_plugin_flow_and_rate_limiting(client):
    # Install ping without any login or API key
    ping = client.post("/api/wordpress/free/register-install", json={
        "site_url": "https://freeblog.example.org",
        "site_id": "wp-free-site-001",
        "wp_version": "6.7",
        "plugin_version": "1.0.0",
    })
    assert ping.status_code == 200
    assert ping.json()["mode"] == "free"

    # Reject unsafe/internal SSRF URL
    ssrf = client.post("/api/wordpress/free/analyze", json={
        "site_url": "http://127.0.0.1:8000",
        "site_id": "wp-free-site-001",
    })
    assert ssrf.status_code == 400

    # Run Free SEO analysis without account, login, or API key
    analyze = client.post("/api/wordpress/free/analyze", json={
        "site_url": "https://freeblog.example.org",
        "site_id": "wp-free-site-001",
        "max_pages": 5,
    })
    assert analyze.status_code == 200
    body = analyze.json()
    assert body["mode"] == "free"
    assert body["ai_access"] is False
    assert "Unlock AI-powered SEO features" in body["upgrade_notice"]
    report_id = body["report"]["id"]
    assert body["report"]["score"] == 78
    assert len(body["report"]["issues"]) == 1

    # Fetch Free reports list and individual report
    reps = client.get("/api/wordpress/free/reports", params={"site_id": "wp-free-site-001"})
    assert reps.status_code == 200
    assert reps.json()["total"] == 1

    detail = client.get(f"/api/wordpress/free/reports/{report_id}", params={"site_id": "wp-free-site-001"})
    assert detail.status_code == 200
    assert detail.json()["report"]["id"] == report_id

    # Free user cannot call Premium AI WordPress endpoints without API key
    ai_block = client.post("/api/wordpress/ai/recommendations", json={"site_url": "https://freeblog.example.org"})
    assert ai_block.status_code == 401

    # Public Free API enforces burst rate limit (default 3/min)
    # (2 calls already made above: 1 SSRF rejected + 1 valid analyze -> 1 more succeeds, 4th returns 429)
    for _ in range(settings.WP_FREE_RATE_LIMIT_BURST_PER_MIN - 2):
        r = client.post("/api/wordpress/free/analyze", json={"site_url": "https://freeblog.example.org", "site_id": "wp-free-site-001"})
        assert r.status_code == 200
    limited = client.post("/api/wordpress/free/analyze", json={"site_url": "https://freeblog.example.org", "site_id": "wp-free-site-001"})
    assert limited.status_code == 429


# ===========================================================================
# 4. PREMIUM WORDPRESS FLOW (PROFESSIONAL & BUSINESS) + API KEY SECURITY
# ===========================================================================

@pytest.mark.parametrize("plan_id,expected_credits", [("professional", 100), ("business", 500)])
def test_premium_wordpress_flow_and_api_key_security(client, fake_db, plan_id, expected_credits):
    reg, headers = _register_and_headers(client, f"{plan_id} WP User", f"{plan_id}_wp@example.com")
    user_id = reg["user"]["id"]

    # Basic user cannot generate API key before upgrading
    blocked_key = client.post("/api/api-keys/generate", json={"name": "Too Early"}, headers=headers)
    assert blocked_key.status_code == 403

    # Upgrade to Professional or Business
    up = client.post("/api/subscription/upgrade", json={"plan": plan_id, "billing_cycle": "monthly"}, headers=headers)
    assert up.status_code == 200
    assert up.json()["credits"]["remaining"] == expected_credits

    # Generate domain-bound API key
    gen = client.post("/api/api-keys/generate", json={
        "name": f"{plan_id} Site Key",
        "allowed_domain": "mywpstore.example.com",
        "expires_in_days": 90,
    }, headers=headers)
    assert gen.status_code == 200
    raw_key = gen.json()["api_key"]
    key_id = gen.json()["key"]["id"]
    assert raw_key.startswith("sp_live_")

    # Verify API key is stored HASHED (never plaintext) in the database
    stored_key = fake_db.api_keys.find_one({"_id": ObjectId(key_id)})
    assert stored_key["key_hash"] != raw_key
    assert "api_key" not in stored_key

    wp_headers = {
        "X-SEOPilot-API-Key": raw_key,
        "X-SEOPilot-Site-URL": "https://mywpstore.example.com",
    }

    # Connect WordPress site
    conn = client.post("/api/wordpress/connect", json={
        "site_url": "https://mywpstore.example.com",
        "site_name": "My WP Store",
        "wp_version": "6.7",
        "plugin_version": "1.0.0",
    }, headers=wp_headers)
    assert conn.status_code == 200
    assert conn.json()["connected"] is True
    assert conn.json()["subscription"]["plan"] == plan_id
    assert conn.json()["credits"]["remaining"] == expected_credits

    # Domain mismatch must be rejected (403)
    wrong_domain = client.get("/api/wordpress/status", headers={
        "X-SEOPilot-API-Key": raw_key,
        "X-SEOPilot-Site-URL": "https://evil-other-site.example.com",
    })
    assert wrong_domain.status_code == 403

    # Verify status endpoint
    st = client.get("/api/wordpress/status", headers=wp_headers)
    assert st.status_code == 200
    assert st.json()["mode"] == "premium"

    # Run WordPress AI Recommendations, Optimization, and Content Suggestions
    with patch("app.services.wordpress_ai_service.generate_recommendations", return_value={"recommendations": [{"title": "Improve H1"}]}):
        rec = client.post("/api/wordpress/ai/recommendations", json={
            "site_url": "https://mywpstore.example.com",
            "issues": FAKE_AUDIT_RESULT["issues"],
        }, headers=wp_headers)
        assert rec.status_code == 200
        assert rec.json()["credits_deducted"] == settings.CREDIT_COST_WP_AI_RECOMMENDATIONS

    with patch("app.routers.wordpress_routes.run_wp_ai_optimization", return_value={"optimization": {"optimized_title": "Great Title"}, "source": "gemini", "plan_tier": plan_id}):
        opt = client.post("/api/wordpress/ai/optimization", json={
            "site_url": "https://mywpstore.example.com",
            "current_title": "Old Title",
        }, headers=wp_headers)
        assert opt.status_code == 200
        assert opt.json()["credits_deducted"] == settings.CREDIT_COST_WP_AI_OPTIMIZATION

    with patch("app.routers.wordpress_routes.run_wp_ai_content_suggestions", return_value={"suggestions": {"primary_keywords": ["seo"]}, "source": "gemini", "plan_tier": plan_id}):
        cnt = client.post("/api/wordpress/ai/content-suggestions", json={
            "site_url": "https://mywpstore.example.com",
            "topic": "SEO Guide",
        }, headers=wp_headers)
        assert cnt.status_code == 200
        assert cnt.json()["credits_deducted"] == settings.CREDIT_COST_WP_AI_CONTENT

    expected_remaining = (
        expected_credits
        - settings.CREDIT_COST_WP_AI_RECOMMENDATIONS
        - settings.CREDIT_COST_WP_AI_OPTIMIZATION
        - settings.CREDIT_COST_WP_AI_CONTENT
    )
    wp_cred = client.get("/api/wordpress/credits", headers=wp_headers)
    assert wp_cred.status_code == 200
    assert wp_cred.json()["balance"]["remaining_credits"] == expected_remaining

    # Expired subscription immediately loses premium AI access (403)
    fake_db.users.update_one(
        {"_id": ObjectId(user_id)},
        {"$set": {"subscription.expires_at": datetime.now(timezone.utc) - timedelta(days=1)}},
    )
    expired_ai = client.post("/api/wordpress/ai/recommendations", json={
        "site_url": "https://mywpstore.example.com",
        "issues": FAKE_AUDIT_RESULT["issues"],
    }, headers=wp_headers)
    assert expired_ai.status_code == 403
    assert "expired" in expired_ai.json()["detail"].lower()

    # Restore expiry, then test Revoked API key rejection (401)
    fake_db.users.update_one(
        {"_id": ObjectId(user_id)},
        {"$set": {"subscription.expires_at": datetime.now(timezone.utc) + timedelta(days=30)}},
    )
    rev = client.delete(f"/api/api-keys/{key_id}", headers=headers)
    assert rev.status_code == 200

    revoked_call = client.get("/api/wordpress/status", headers=wp_headers)
    assert revoked_call.status_code == 401

    # Invalid API key must be rejected (401)
    bad_call = client.get("/api/wordpress/status", headers={"X-SEOPilot-API-Key": "sp_live_invalid_fake_key"})
    assert bad_call.status_code == 401


# ===========================================================================
# 5. PRIVATE DEVELOPER DASHBOARD RBAC & REAL ANALYTICS
# ===========================================================================

def test_admin_dashboard_rbac_and_real_analytics(client, fake_db):
    # Normal client must receive 403 on ALL developer endpoints
    _, user_headers = _register_and_headers(client, "Normal Client", "client@example.com")
    for path in [
        "/api/admin/dashboard",
        "/api/admin/users",
        "/api/admin/websites",
        "/api/admin/credits",
        "/api/admin/ai-usage",
        "/api/admin/wordpress-connections",
        "/api/admin/logs",
    ]:
        res = client.get(path, headers=user_headers)
        assert res.status_code == 403, f"Expected 403 for normal user on {path}, got {res.status_code}"

    # Registering never grants admin, even with the old developer email
    dev_reg, dev_headers = _register_and_headers(client, "Lead Dev", "developer@seopilot.com")
    assert dev_reg["user"]["role"] == "user"
    assert client.get("/api/admin/dashboard", headers=dev_headers).status_code == 403

    # Legacy "developer" role in the DB is auto-upgraded to super_admin
    fake_db.users.update_one({"email": "developer@seopilot.com"}, {"$set": {"role": "developer"}})
    me = client.get("/api/auth/me", headers=dev_headers).json()["user"]
    assert me["role"] == "super_admin"

    ov = client.get("/api/admin/dashboard", headers=dev_headers)
    assert ov.status_code == 200
    assert ov.json()["overview"]["total_registered_users"] == 2

    users_res = client.get("/api/admin/users", params={"search": "client"}, headers=dev_headers)
    assert users_res.status_code == 200
    assert users_res.json()["total"] == 1
    assert users_res.json()["users"][0]["email"] == "client@example.com"

    logs_res = client.get("/api/admin/logs", params={"event_type": "user_registration"}, headers=dev_headers)
    assert logs_res.status_code == 200
    assert logs_res.json()["total"] >= 2

    for path in [
        "/api/admin/websites",
        "/api/admin/credits",
        "/api/admin/ai-usage",
        "/api/admin/wordpress-connections",
    ]:
        assert client.get(path, headers=dev_headers).status_code == 200


# ===========================================================================
# 6. REGRESSION TESTS (EXISTING MODULES CONTINUE WORKING)
# ===========================================================================

def test_existing_modules_regression(client):
    # Register & Login & /me
    _, headers = _register_and_headers(client, "Reg User", "regression@example.com")
    login_res = client.post("/api/auth/login", json={"email": "regression@example.com", "password": "Password123!"})
    assert login_res.status_code == 200
    me_res = client.get("/api/auth/me", headers=headers)
    assert me_res.status_code == 200
    assert me_res.json()["user"]["email"] == "regression@example.com"

    # Website CRUD
    add_res = client.post("/api/websites/", json={"url": "https://regression.example.com", "name": "Regression"}, headers=headers)
    assert add_res.status_code == 200
    wid = add_res.json()["website"]["id"]

    list_res = client.get("/api/websites/", headers=headers)
    assert list_res.status_code == 200
    assert len(list_res.json()["websites"]) == 1

    # Sync crawl -> SEO report, issues, pages, history
    crawl_res = client.post("/api/crawler/start", json={"website_id": wid, "async_mode": False}, headers=headers)
    assert crawl_res.status_code == 200
    report_id = crawl_res.json()["crawl_id"]

    assert client.get(f"/api/seo/report/{wid}", headers=headers).status_code == 200
    assert client.get(f"/api/seo/issues/{wid}", headers=headers).status_code == 200
    assert client.get(f"/api/seo/pages/{wid}", headers=headers).status_code == 200
    assert client.get("/api/reports/history", headers=headers).status_code == 200
    assert client.get(f"/api/reports/{report_id}", headers=headers).status_code == 200

    # Automatic Fixes generate & approve
    fix_gen = client.post("/api/fixes/generate", json={"website_id": wid}, headers=headers)
    assert fix_gen.status_code == 200
    fixes = fix_gen.json()["fixes"]
    if fixes:
        fix_id = fixes[0]["id"]
        app_res = client.post(f"/api/fixes/{fix_id}/apply", headers=headers)
        assert app_res.status_code == 200

    # Delete website
    del_res = client.delete(f"/api/websites/{wid}", headers=headers)
    assert del_res.status_code == 200


# ===========================================================================
# 7. EMAIL OTP VERIFICATION
# ===========================================================================

def _otp_setup(monkeypatch):
    from app.config.settings import settings as app_settings
    import app.services.otp_service as otp_mod

    monkeypatch.setattr(app_settings._base, "EMAIL_VERIFICATION_REQUIRED", True)
    sent = {}
    monkeypatch.setitem(otp_mod._SENDERS, "register", lambda email, name, otp: sent.update(email=email, otp=otp))
    return app_settings, sent


def _wrong(otp):
    return "000000" if otp != "000000" else "111111"


def test_three_step_registration(client, fake_db, monkeypatch):
    _, sent = _otp_setup(monkeypatch)
    email = "otp@example.com"

    # One-step register is disabled while verification is required
    assert client.post("/api/auth/register", json={"name": "Xavier", "email": email, "password": "Password123!"}).status_code == 400

    # Step 1: name + email -> OTP, no account yet
    start = client.post("/api/auth/register/start", json={"name": "Otp User", "email": email})
    assert start.status_code == 200, start.text
    assert sent["email"] == email
    assert fake_db.users.find_one({"email": email}) is None

    # Step 2: wrong code rejected, right code gives setup token
    assert client.post("/api/auth/register/verify", json={"email": email, "otp": _wrong(sent["otp"])}).status_code == 400
    ver = client.post("/api/auth/register/verify", json={"email": email, "otp": sent["otp"]})
    assert ver.status_code == 200, ver.text
    token = ver.json()["setup_token"]
    # OTP is single use
    assert client.post("/api/auth/register/verify", json={"email": email, "otp": sent["otp"]}).status_code == 400

    # Step 3: password rules
    def complete(pw, confirm=None, tok=token):
        return client.post("/api/auth/register/complete", json={
            "email": email, "setup_token": tok, "password": pw, "confirm_password": confirm or pw,
        })

    assert complete("Password123!", "Password123?").status_code == 400  # mismatch
    for weak in ["short1!", "password123!", "Password!!!", "Password123"]:
        res = complete(weak)
        assert res.status_code == 400, weak
    assert complete("Password123!", tok="x" * 40).status_code == 400  # bad token

    done = complete("Password123!")
    assert done.status_code == 200, done.text
    assert done.json()["access_token"]
    assert done.json()["user"]["email_verified"] is True
    assert done.json()["user"]["name"] == "Otp User"
    assert fake_db.pending_registrations.find_one({"email": email}) is None

    # Account works and cannot be registered again
    assert client.post("/api/auth/login", json={"email": email, "password": "Password123!"}).status_code == 200
    assert client.post("/api/auth/register/start", json={"name": "Again", "email": email}).status_code == 409


def test_otp_max_attempts(client, fake_db, monkeypatch):
    app_settings, sent = _otp_setup(monkeypatch)
    client.post("/api/auth/register/start", json={"name": "Brute", "email": "brute@example.com"})

    for _ in range(app_settings.OTP_MAX_ATTEMPTS):
        res = client.post("/api/auth/register/verify", json={"email": "brute@example.com", "otp": _wrong(sent["otp"])})
        assert res.status_code == 400
    # Even the correct code fails once attempts are used up
    res = client.post("/api/auth/register/verify", json={"email": "brute@example.com", "otp": sent["otp"]})
    assert res.status_code == 429


# ===========================================================================
# 8. SUPER ADMIN USER MANAGEMENT
# ===========================================================================

def test_super_admin_user_management(client, fake_db):
    _, admin_headers = _register_and_headers(client, "Admin", "admin@example.com")
    fake_db.users.update_one({"email": "admin@example.com"}, {"$set": {"role": "super_admin"}})
    user_reg, user_headers = _register_and_headers(client, "Target", "target@example.com")
    uid = user_reg["user"]["id"]
    admin_id = client.get("/api/auth/me", headers=admin_headers).json()["user"]["id"]

    # Normal user cannot use admin actions
    assert client.get(f"/api/admin/users/{uid}", headers=user_headers).status_code == 403

    # Detail page
    detail = client.get(f"/api/admin/users/{uid}", headers=admin_headers)
    assert detail.status_code == 200
    assert detail.json()["user"]["email"] == "target@example.com"
    assert detail.json()["stats"]["total_websites"] == 0

    # Plan + credits
    assert client.patch(f"/api/admin/users/{uid}/plan", json={"plan": "professional"}, headers=admin_headers).status_code == 200
    res = client.post(f"/api/admin/users/{uid}/credits", json={"amount": 50, "reason": "bonus"}, headers=admin_headers)
    assert res.status_code == 200
    assert res.json()["user"]["credits"]["remaining"] == 150
    res = client.post(f"/api/admin/users/{uid}/credits", json={"amount": -1000}, headers=admin_headers)
    assert res.json()["user"]["credits"]["remaining"] == 0  # never negative

    # Suspend blocks the user's token
    assert client.patch(f"/api/admin/users/{uid}/status", json={"status": "suspended"}, headers=admin_headers).status_code == 200
    assert client.get("/api/auth/me", headers=user_headers).status_code == 403
    client.patch(f"/api/admin/users/{uid}/status", json={"status": "active"}, headers=admin_headers)

    # Admin cannot act on themselves
    assert client.patch(f"/api/admin/users/{admin_id}/status", json={"status": "suspended"}, headers=admin_headers).status_code == 400
    assert client.delete(f"/api/admin/users/{admin_id}", headers=admin_headers).status_code == 400

    # Create user with password, then login works without OTP
    created = client.post("/api/admin/users", json={"name": "Made", "email": "made@example.com", "password": "Password123!"}, headers=admin_headers)
    assert created.status_code == 200
    assert client.post("/api/auth/login", json={"email": "made@example.com", "password": "Password123!"}).status_code == 200

    # Delete
    assert client.delete(f"/api/admin/users/{uid}", headers=admin_headers).status_code == 200
    assert fake_db.users.find_one({"email": "target@example.com"}) is None


# ===========================================================================
# 9. COMPANIES, REGISTRATION STATS & WEBSITE DRILL-DOWN
# ===========================================================================

def test_admin_companies_and_website_detail(client, fake_db, monkeypatch):
    _, admin_headers = _register_and_headers(client, "Admin", "boss@example.com")
    fake_db.users.update_one({"email": "boss@example.com"}, {"$set": {"role": "super_admin"}})

    # Company captured during 3-step registration
    from app.config.settings import settings as app_settings
    import app.services.otp_service as otp_mod
    monkeypatch.setattr(app_settings._base, "EMAIL_VERIFICATION_REQUIRED", True)
    sent = {}
    monkeypatch.setitem(otp_mod._SENDERS, "register", lambda email, name, otp: sent.update(otp=otp))
    client.post("/api/auth/register/start", json={"name": "Asha", "email": "asha@acme.com", "company": "Acme Corp"})
    tok = client.post("/api/auth/register/verify", json={"email": "asha@acme.com", "otp": sent["otp"]}).json()["setup_token"]
    done = client.post("/api/auth/register/complete", json={
        "email": "asha@acme.com", "setup_token": tok, "password": "Password123!", "confirm_password": "Password123!"})
    assert done.json()["user"]["company"] == "Acme Corp"
    monkeypatch.setattr(app_settings._base, "EMAIL_VERIFICATION_REQUIRED", False)
    asha_headers = {"Authorization": f"Bearer {done.json()['access_token']}"}

    # Second Acme member created by admin with different casing -> same company
    created = client.post("/api/admin/users", json={
        "name": "Ravi", "email": "ravi@acme.com", "password": "Password123!", "company": "acme corp"}, headers=admin_headers)
    assert created.status_code == 200

    site = client.post("/api/websites", json={"name": "Acme", "url": "https://acme.example"}, headers=asha_headers)
    assert site.status_code in (200, 201), site.text
    site_id = site.json().get("id") or site.json().get("website", {}).get("id") or site.json().get("_id")

    comps = client.get("/api/admin/companies", headers=admin_headers).json()["companies"]
    acme = next(c for c in comps if c["company"].lower() == "acme corp")
    assert acme["total_members"] == 2
    assert acme["total_websites"] == 1
    assert comps[-1]["company"] == "No company"  # admin has no company -> last

    # Plan filter
    assert client.get("/api/admin/companies", params={"plan": "business"}, headers=admin_headers).json()["total"] == 0

    stats = client.get("/api/admin/registrations", headers=admin_headers).json()
    assert stats["total_registered"] == 3
    assert stats["users_with_websites"] == 1
    assert stats["total_companies"] == 1

    if site_id:
        detail = client.get(f"/api/admin/websites/{site_id}", headers=admin_headers)
        assert detail.status_code == 200
        assert detail.json()["owner"]["company"] == "Acme Corp"

    # Normal users are blocked
    assert client.get("/api/admin/companies", headers=asha_headers).status_code == 403
