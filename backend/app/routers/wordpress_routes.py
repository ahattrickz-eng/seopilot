"""WordPress Plugin Integration API routes.

Supports TWO user modes:
1. TYPE A — FREE WORDPRESS USERS (NO LOGIN / NO API KEY REQUIRED):
   - Restricted public API with sliding-window rate limiting, SSRF URL validation,
     abuse protection, and strict crawl page cap.
   - Standard SEO analysis, SEO issue detection, and report retrieval/download.
   - Zero access to AI endpoints.

2. TYPE B — PREMIUM WORDPRESS USERS (API KEY AUTHENTICATED):
   - Backend validates hashed API key, expiration, revocation, domain binding,
     user account status, active Professional/Business subscription, and credits.
   - Reuses existing crawler/SEO analyzer and Google Gemini AI services.
   - Atomically deducts credits on successful AI operations; refunds on failure.
"""

from datetime import datetime, timezone
import hashlib
from typing import Any

from app.database.ids import ObjectId
from app.database.ids import InvalidId
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, Field

from app.config.settings import settings
from app.database.connection import get_database
from app.services.activity_log_service import log_system_event
from app.services.api_key_service import normalize_domain, verify_wordpress_api_key
from app.services.crawl_service import run_seo_analysis
from app.services.credit_service import (
    credit_protected_operation,
    get_credit_balance,
    get_credit_history,
)
from app.services.rate_limiter import rate_limiter
from app.services.subscription_service import (
    enforce_ai_feature_access,
    enforce_wordpress_premium_access,
    get_credit_costs,
)
from app.services.wordpress_ai_service import (
    run_wp_ai_content_suggestions,
    run_wp_ai_optimization,
    run_wp_ai_recommendations,
)
from app.utils.security import is_safe_public_url
from app.utils.url_validator import validate_url


router = APIRouter(prefix="/wordpress", tags=["WordPress Plugin Integration"])


# -----------------------------
# Request Schemas
# -----------------------------

class FreeInstallPingRequest(BaseModel):
    site_url: str = Field(min_length=4, max_length=500)
    site_id: str = Field(default="", max_length=128)
    wp_version: str = Field(default="", max_length=40)
    plugin_version: str = Field(default="1.0.0", max_length=40)


class FreeAnalyzeRequest(BaseModel):
    site_url: str = Field(min_length=4, max_length=500)
    site_id: str = Field(default="", max_length=128)
    max_pages: int | None = Field(default=None, ge=1, le=20)
    plugin_version: str = Field(default="1.0.0", max_length=40)


class PremiumConnectRequest(BaseModel):
    site_url: str = Field(min_length=4, max_length=500)
    site_name: str = Field(default="", max_length=200)
    site_id: str = Field(default="", max_length=128)
    wp_version: str = Field(default="", max_length=40)
    plugin_version: str = Field(default="1.0.0", max_length=40)


class PremiumAnalyzeRequest(BaseModel):
    site_url: str = Field(min_length=4, max_length=500)
    site_id: str = Field(default="", max_length=128)
    max_pages: int | None = Field(default=25, ge=1, le=200)


class WpAiRecommendationsRequest(BaseModel):
    site_url: str = Field(min_length=4, max_length=500)
    report_id: str | None = None
    issues: list[dict] = Field(default_factory=list)


class WpAiOptimizationRequest(BaseModel):
    site_url: str = Field(min_length=4, max_length=500)
    page_url: str = Field(default="", max_length=500)
    current_title: str = Field(default="", max_length=300)
    current_meta_description: str = Field(default="", max_length=500)
    content_excerpt: str = Field(default="", max_length=8000)
    focus_keyword: str = Field(default="", max_length=120)
    issues: list[dict] = Field(default_factory=list)


class WpAiContentRequest(BaseModel):
    site_url: str = Field(min_length=4, max_length=500)
    topic: str = Field(default="", max_length=300)
    current_content: str = Field(default="", max_length=8000)
    target_audience: str = Field(default="", max_length=250)


# -----------------------------
# Helpers
# -----------------------------

def _derive_site_id(site_id: str, site_url: str) -> str:
    clean = (site_id or "").strip()
    if clean:
        return clean[:128]
    domain = normalize_domain(site_url) or site_url.strip().lower()
    return hashlib.sha256(domain.encode("utf-8")).hexdigest()[:32]


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _validate_target_url(raw_url: str) -> str:
    cleaned = raw_url.strip().rstrip("/")
    if not validate_url(cleaned) or not is_safe_public_url(cleaned):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please provide a valid, publicly reachable HTTP/HTTPS website URL.",
        )
    return cleaned


def _record_wp_usage(
    db,
    *,
    mode: str,
    event_type: str,
    site_id: str,
    site_domain: str,
    user_id: str | None = None,
    plan: str = "free_plugin",
    plugin_version: str = "",
    metadata: dict[str, Any] | None = None,
) -> None:
    try:
        db.wordpress_usage.insert_one({
            "mode": mode,
            "event_type": event_type,
            "site_id": site_id,
            "site_domain": site_domain,
            "user_id": user_id,
            "plan": plan,
            "plugin_version": plugin_version,
            "metadata": metadata or {},
            "created_at": datetime.now(timezone.utc),
        })
    except Exception:
        pass


def _serialize_wp_report(doc: dict) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "site_id": doc.get("site_id", ""),
        "site_url": doc.get("site_url", ""),
        "mode": doc.get("mode", "free"),
        "score": doc.get("score", 0),
        "grade": doc.get("grade", "N/A"),
        "pages_scanned": doc.get("pages_scanned", 0),
        "category_scores": doc.get("category_scores", {}),
        "crawl_stats": doc.get("crawl_stats", {}),
        "issues": doc.get("issues", []),
        "recommended_improvements": doc.get("recommended_improvements", []),
        "summary": doc.get("summary", {}),
        "created_at": doc.get("created_at"),
    }


def _bump_connection_counters(db, user_id: str, site_domain: str, *, ai: bool = False) -> None:
    now = datetime.now(timezone.utc)
    inc = {"api_requests": 1}
    if ai:
        inc["ai_requests"] = 1
    query: dict[str, Any] = {"user_id": user_id, "status": "connected"}
    if site_domain:
        query["site_domain"] = site_domain
    db.wordpress_connections.update_one(
        query,
        {"$set": {"last_seen_at": now, "updated_at": now}, "$inc": inc},
    )


# ============================================================
# TYPE A: FREE WORDPRESS PLUGIN ENDPOINTS (NO LOGIN REQUIRED)
# ============================================================

@router.post("/free/register-install")
def register_free_install(
    data: FreeInstallPingRequest,
    request: Request,
):
    """Lightweight public ping when plugin is activated so installs are measurable."""
    ip = _client_ip(request)
    rate_limiter.check(f"wp_install:{ip}", max_requests=20, window_seconds=3600)

    db = get_database()
    domain = normalize_domain(data.site_url)
    site_id = _derive_site_id(data.site_id, data.site_url)
    now = datetime.now(timezone.utc)

    db.wordpress_usage.update_one(
        {"event_type": "plugin_install", "site_id": site_id},
        {
            "$set": {
                "mode": "free",
                "event_type": "plugin_install",
                "site_id": site_id,
                "site_domain": domain,
                "site_url": data.site_url.strip(),
                "wp_version": data.wp_version,
                "plugin_version": data.plugin_version,
                "last_seen_at": now,
            },
            "$setOnInsert": {"created_at": now},
        },
        upsert=True,
    )

    return {
        "status": "registered",
        "site_id": site_id,
        "mode": "free",
        "max_crawl_pages": int(settings.WP_FREE_MAX_CRAWL_PAGES),
    }


@router.post("/free/analyze")
def free_wordpress_analyze(
    data: FreeAnalyzeRequest,
    request: Request,
):
    """Public rate-limited SEO analysis for Free WordPress users (no account or API key required)."""
    ip = _client_ip(request)
    site_id = _derive_site_id(data.site_id, data.site_url)

    # Multi-tier abuse protection: burst per minute + hourly cap per IP & site
    rate_limiter.check(
        f"wp_free_burst:{ip}",
        max_requests=max(1, int(settings.WP_FREE_RATE_LIMIT_BURST_PER_MIN)),
        window_seconds=60,
    )
    rate_limiter.check(
        f"wp_free_hour:{ip}:{site_id}",
        max_requests=max(2, int(settings.WP_FREE_RATE_LIMIT_PER_HOUR)),
        window_seconds=3600,
    )

    clean_url = _validate_target_url(data.site_url)
    domain = normalize_domain(clean_url)
    page_cap = min(
        max(1, int(settings.WP_FREE_MAX_CRAWL_PAGES)),
        int(data.max_pages or settings.WP_FREE_MAX_CRAWL_PAGES),
    )

    db = get_database()
    try:
        audit = run_seo_analysis(
            url=clean_url,
            max_pages=page_cap,
            max_depth=2,
            timeout_seconds=15,
            concurrency=3,
        )
    except Exception as err:
        log_system_event(
            "api_error",
            f"WordPress free analysis failed for {clean_url}: {err}",
            severity="error",
            source="wordpress_free",
            metadata={"site_id": site_id, "site_url": clean_url},
            db=db,
        )
        raise HTTPException(
            status_code=502,
            detail=f"SEO analysis failed for {clean_url}: {str(err)}",
        )

    now = datetime.now(timezone.utc)
    report_doc = {
        "site_id": site_id,
        "site_url": clean_url,
        "site_domain": domain,
        "mode": "free",
        "score": audit.get("score", 0),
        "grade": audit.get("grade", "N/A"),
        "pages_scanned": audit.get("pages_scanned", 0),
        "category_scores": audit.get("category_scores", {}),
        "crawl_stats": audit.get("crawl_stats", {}),
        "issues": audit.get("issues", []),
        "recommended_improvements": audit.get("recommended_improvements", []),
        "summary": audit.get("summary", {}),
        "created_at": now,
    }
    res = db.wordpress_free_reports.insert_one(report_doc)
    report_doc["_id"] = res.inserted_id

    _record_wp_usage(
        db,
        mode="free",
        event_type="free_analyze",
        site_id=site_id,
        site_domain=domain,
        plugin_version=data.plugin_version,
        metadata={"report_id": str(res.inserted_id), "score": report_doc["score"], "pages_scanned": report_doc["pages_scanned"]},
    )

    log_system_event(
        "wordpress_free_usage",
        f"Free WordPress SEO analysis completed for {domain} (score {report_doc['score']}/100)",
        source="wordpress_free",
        metadata={"site_id": site_id, "site_domain": domain, "score": report_doc["score"]},
        db=db,
    )

    return {
        "message": "Standard SEO analysis completed successfully.",
        "mode": "free",
        "ai_access": False,
        "upgrade_notice": (
            "Unlock AI-powered SEO features by creating a SEOPilot account "
            "and subscribing to a Professional or Business plan."
        ),
        "report": _serialize_wp_report(report_doc),
    }


@router.get("/free/reports")
def free_wordpress_reports(
    request: Request,
    site_id: str | None = Query(default=None),
    site_url: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
):
    """Retrieve stored standard SEO reports for a Free WordPress installation."""
    ip = _client_ip(request)
    rate_limiter.check(f"wp_free_reports:{ip}", max_requests=60, window_seconds=60)

    if not site_id and not site_url:
        raise HTTPException(
            status_code=400,
            detail="Provide site_id or site_url to retrieve reports.",
        )

    resolved_site_id = _derive_site_id(site_id or "", site_url or "")
    db = get_database()
    docs = list(
        db.wordpress_free_reports.find({"site_id": resolved_site_id, "mode": "free"})
        .sort("created_at", -1)
        .limit(limit)
    )
    return {
        "site_id": resolved_site_id,
        "mode": "free",
        "reports": [_serialize_wp_report(d) for d in docs],
        "total": len(docs),
    }


@router.get("/free/reports/{report_id}")
def free_wordpress_report_detail(
    report_id: str,
    request: Request,
    site_id: str = Query(min_length=1),
):
    """Retrieve a single Free WordPress report by ID (scoped to site_id)."""
    ip = _client_ip(request)
    rate_limiter.check(f"wp_free_report_detail:{ip}", max_requests=60, window_seconds=60)

    try:
        oid = ObjectId(report_id)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="Invalid report ID")

    db = get_database()
    doc = db.wordpress_free_reports.find_one({"_id": oid, "site_id": site_id, "mode": "free"})
    if not doc:
        raise HTTPException(status_code=404, detail="Report not found")

    return {"report": _serialize_wp_report(doc)}


# ============================================================
# TYPE B: PREMIUM WORDPRESS PLUGIN ENDPOINTS (API KEY REQUIRED)
# ============================================================

@router.post("/connect")
def connect_wordpress_account(
    data: PremiumConnectRequest,
    auth_ctx: dict = Depends(verify_wordpress_api_key),
):
    """Validate API key, subscription, credits, and register/activate WordPress site connection."""
    user = auth_ctx["user"]
    enforce_wordpress_premium_access(user)

    db = get_database()
    site_url = data.site_url.strip().rstrip("/")
    domain = normalize_domain(site_url)
    if not domain:
        raise HTTPException(status_code=400, detail="Invalid WordPress site URL")

    # Also enforce key domain binding if set
    allowed_domain = auth_ctx["api_key"].get("allowed_domain")
    if allowed_domain and allowed_domain != domain:
        raise HTTPException(
            status_code=403,
            detail=f"This API key is bound to domain '{allowed_domain}' and cannot connect '{domain}'.",
        )

    site_id = _derive_site_id(data.site_id, site_url)
    now = datetime.now(timezone.utc)
    sub = user["subscription"]

    db.wordpress_connections.update_one(
        {"user_id": user["id"], "site_domain": domain},
        {
            "$set": {
                "user_id": user["id"],
                "user_email": user["email"],
                "api_key_id": auth_ctx["api_key_id"],
                "site_id": site_id,
                "site_url": site_url,
                "site_domain": domain,
                "site_name": data.site_name or domain,
                "wp_version": data.wp_version,
                "plugin_version": data.plugin_version,
                "plan": sub["effective_plan"],
                "status": "connected",
                "last_seen_at": now,
                "updated_at": now,
            },
            "$setOnInsert": {
                "connected_at": now,
                "api_requests": 1,
                "ai_requests": 0,
            },
        },
        upsert=True,
    )

    _record_wp_usage(
        db,
        mode="premium",
        event_type="premium_connect",
        site_id=site_id,
        site_domain=domain,
        user_id=user["id"],
        plan=sub["effective_plan"],
        plugin_version=data.plugin_version,
    )

    log_system_event(
        "wordpress_connection",
        f"Connected WordPress site {domain} ({sub['plan_name']} plan)",
        user_id=user["id"],
        user_email=user["email"],
        source="wordpress",
        metadata={"site_domain": domain, "plan": sub["effective_plan"], "wp_version": data.wp_version},
        db=db,
    )

    return {
        "connected": True,
        "message": f"Connected to SEOPilot ({sub['plan_name']} Plan).",
        "account": {
            "name": user["name"],
            "email": user["email"],
        },
        "subscription": {
            "plan": sub["effective_plan"],
            "plan_name": sub["plan_name"],
            "status": sub["status"],
            "expires_at": sub["expires_at"],
            "features": sub["features"],
        },
        "credits": user["credits"],
        "credit_costs": get_credit_costs(),
        "site": {
            "site_id": site_id,
            "site_url": site_url,
            "site_domain": domain,
        },
    }


@router.post("/disconnect")
def disconnect_wordpress_account(
    auth_ctx: dict = Depends(verify_wordpress_api_key),
    x_seopilot_site_url: str | None = Header(default=None, alias="X-SEOPilot-Site-URL"),
):
    """Mark a WordPress connection as disconnected."""
    db = get_database()
    user = auth_ctx["user"]
    domain = normalize_domain(x_seopilot_site_url) or auth_ctx.get("site_domain", "")
    now = datetime.now(timezone.utc)

    query: dict[str, Any] = {"user_id": user["id"], "api_key_id": auth_ctx["api_key_id"]}
    if domain:
        query["site_domain"] = domain

    db.wordpress_connections.update_many(
        query,
        {"$set": {"status": "disconnected", "disconnected_at": now, "updated_at": now}},
    )

    log_system_event(
        "wordpress_connection",
        f"Disconnected WordPress site {domain or 'all'}",
        user_id=user["id"],
        user_email=user["email"],
        source="wordpress",
        db=db,
    )

    return {"connected": False, "message": "WordPress site disconnected from SEOPilot."}


@router.get("/status")
def wordpress_connection_status(
    auth_ctx: dict = Depends(verify_wordpress_api_key),
):
    """Return authoritative backend-verified subscription status, permissions, and credit balance."""
    user = auth_ctx["user"]
    sub = user["subscription"]
    db = get_database()

    _bump_connection_counters(db, user["id"], auth_ctx.get("site_domain", ""), ai=False)

    is_premium = sub["effective_plan"] in ("professional", "business") and sub["is_active"]
    return {
        "connected": is_premium,
        "mode": "premium" if is_premium else "free",
        "account": {
            "name": user["name"],
            "email": user["email"],
        },
        "subscription": {
            "plan": sub["effective_plan"],
            "plan_name": sub["plan_name"],
            "status": sub["status"],
            "is_active": sub["is_active"],
            "is_expired": sub["is_expired"],
            "expires_at": sub["expires_at"],
            "features": sub["features"],
        },
        "credits": user["credits"],
        "credit_costs": get_credit_costs(),
    }


@router.post("/analyze")
def premium_wordpress_analyze(
    data: PremiumAnalyzeRequest,
    auth_ctx: dict = Depends(verify_wordpress_api_key),
):
    """Run expanded SEO analysis for a connected Professional or Business WordPress site."""
    user = auth_ctx["user"]
    enforce_wordpress_premium_access(user)

    clean_url = _validate_target_url(data.site_url)
    domain = normalize_domain(clean_url)
    site_id = _derive_site_id(data.site_id, clean_url)
    sub = user["subscription"]

    plan_cap = 100 if sub["effective_plan"] == "business" else 40
    effective_pages = min(plan_cap, int(data.max_pages or 25))

    db = get_database()
    try:
        audit = run_seo_analysis(
            url=clean_url,
            max_pages=effective_pages,
            max_depth=4,
            timeout_seconds=20,
            concurrency=4,
        )
    except Exception as err:
        raise HTTPException(status_code=502, detail=f"WordPress SEO analysis failed: {str(err)}")

    now = datetime.now(timezone.utc)
    report_doc = {
        "user_id": user["id"],
        "site_id": site_id,
        "site_url": clean_url,
        "site_domain": domain,
        "mode": "premium",
        "plan": sub["effective_plan"],
        "score": audit.get("score", 0),
        "grade": audit.get("grade", "N/A"),
        "pages_scanned": audit.get("pages_scanned", 0),
        "category_scores": audit.get("category_scores", {}),
        "crawl_stats": audit.get("crawl_stats", {}),
        "issues": audit.get("issues", []),
        "recommended_improvements": audit.get("recommended_improvements", []),
        "summary": audit.get("summary", {}),
        "created_at": now,
    }
    res = db.wordpress_free_reports.insert_one(report_doc)
    report_doc["_id"] = res.inserted_id

    _bump_connection_counters(db, user["id"], domain, ai=False)
    _record_wp_usage(
        db,
        mode="premium",
        event_type="premium_analyze",
        site_id=site_id,
        site_domain=domain,
        user_id=user["id"],
        plan=sub["effective_plan"],
        metadata={"report_id": str(res.inserted_id), "score": report_doc["score"]},
    )

    return {
        "message": "Premium WordPress SEO analysis completed.",
        "mode": "premium",
        "plan": sub["effective_plan"],
        "report": _serialize_wp_report(report_doc),
    }


@router.get("/reports")
def premium_wordpress_reports(
    auth_ctx: dict = Depends(verify_wordpress_api_key),
    site_id: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
):
    """List reports for a connected Premium WordPress account."""
    user = auth_ctx["user"]
    enforce_wordpress_premium_access(user)

    db = get_database()
    query: dict[str, Any] = {"user_id": user["id"], "mode": "premium"}
    if site_id:
        query["site_id"] = site_id

    docs = list(db.wordpress_free_reports.find(query).sort("created_at", -1).limit(limit))
    return {
        "mode": "premium",
        "plan": user["subscription"]["effective_plan"],
        "reports": [_serialize_wp_report(d) for d in docs],
        "total": len(docs),
    }


@router.post("/ai/recommendations")
def wordpress_ai_recommendations(
    data: WpAiRecommendationsRequest,
    auth_ctx: dict = Depends(verify_wordpress_api_key),
    x_idempotency_key: str | None = Header(default=None),
):
    """Generate Gemini AI Recommendations for a Premium WordPress user and deduct credits atomically."""
    user = auth_ctx["user"]
    enforce_ai_feature_access(user, feature_key="ai_recommendations")

    db = get_database()
    domain = normalize_domain(data.site_url)
    issues = list(data.issues or [])

    if not issues and data.report_id:
        try:
            rep = db.wordpress_free_reports.find_one({"_id": ObjectId(data.report_id)})
            if rep:
                issues = rep.get("issues") or []
        except (InvalidId, TypeError):
            pass

    if not issues:
        # Look up most recent report for this domain
        rep = db.wordpress_free_reports.find_one(
            {"site_domain": domain},
            sort=[("created_at", -1)],
        )
        if rep:
            issues = rep.get("issues") or []

    if not issues:
        return {
            "message": "No SEO issues available. Run an SEO analysis first.",
            "recommendations": [],
            "credits_deducted": 0,
            "credits_remaining": user["credits"]["remaining"],
        }

    try:
        with credit_protected_operation(
            db,
            user["id"],
            "wordpress_ai_recommendations",
            source="wordpress",
            idempotency_key=x_idempotency_key,
            metadata={"site_url": data.site_url, "site_domain": domain},
        ) as res:
            ai_out = run_wp_ai_recommendations(data.site_url, issues)
    except HTTPException:
        raise
    except Exception as err:
        log_system_event(
            "api_error",
            f"WordPress AI recommendations failed for {domain}: {err}",
            user_id=user["id"],
            user_email=user["email"],
            severity="error",
            source="wordpress",
            db=db,
        )
        raise HTTPException(status_code=502, detail=f"AI recommendations failed: {str(err)}")

    _bump_connection_counters(db, user["id"], domain, ai=True)
    _record_wp_usage(
        db,
        mode="premium",
        event_type="ai_recommendations",
        site_id=_derive_site_id("", data.site_url),
        site_domain=domain,
        user_id=user["id"],
        plan=user["subscription"]["effective_plan"],
        metadata={"credits_deducted": res["cost"]},
    )
    log_system_event(
        "ai_request",
        f"WordPress AI recommendations completed for {domain}",
        user_id=user["id"],
        user_email=user["email"],
        source="wordpress",
        metadata={"operation": "wordpress_ai_recommendations", "credits_deducted": res["cost"]},
        db=db,
    )

    return {
        "message": "AI recommendations generated successfully.",
        "recommendations": ai_out["recommendations"],
        "source": ai_out["source"],
        "credits_deducted": res["cost"],
        "credits_remaining": res["credits_after"],
    }


@router.post("/ai/optimization")
def wordpress_ai_optimization(
    data: WpAiOptimizationRequest,
    auth_ctx: dict = Depends(verify_wordpress_api_key),
    x_idempotency_key: str | None = Header(default=None),
):
    """Generate Gemini AI SEO Optimization (meta, H1, schema, fixes) for a Premium WordPress user."""
    user = auth_ctx["user"]
    enforce_ai_feature_access(user, feature_key="ai_seo_optimization")

    db = get_database()
    domain = normalize_domain(data.site_url)
    plan_tier = user["subscription"]["effective_plan"]

    try:
        with credit_protected_operation(
            db,
            user["id"],
            "wordpress_ai_optimization",
            source="wordpress",
            idempotency_key=x_idempotency_key,
            metadata={"site_url": data.site_url, "page_url": data.page_url},
        ) as res:
            ai_out = run_wp_ai_optimization(
                site_url=data.site_url,
                page_url=data.page_url,
                current_title=data.current_title,
                current_meta_description=data.current_meta_description,
                content_excerpt=data.content_excerpt,
                focus_keyword=data.focus_keyword,
                issues=data.issues,
                plan_tier=plan_tier,
            )
    except HTTPException:
        raise
    except Exception as err:
        log_system_event(
            "api_error",
            f"WordPress AI optimization failed for {domain}: {err}",
            user_id=user["id"],
            user_email=user["email"],
            severity="error",
            source="wordpress",
            db=db,
        )
        raise HTTPException(status_code=502, detail=f"AI optimization failed: {str(err)}")

    _bump_connection_counters(db, user["id"], domain, ai=True)
    _record_wp_usage(
        db,
        mode="premium",
        event_type="ai_optimization",
        site_id=_derive_site_id("", data.site_url),
        site_domain=domain,
        user_id=user["id"],
        plan=plan_tier,
        metadata={"credits_deducted": res["cost"]},
    )
    log_system_event(
        "ai_request",
        f"WordPress AI optimization completed for {domain}",
        user_id=user["id"],
        user_email=user["email"],
        source="wordpress",
        metadata={"operation": "wordpress_ai_optimization", "credits_deducted": res["cost"]},
        db=db,
    )

    return {
        "message": "AI SEO optimization generated successfully.",
        "optimization": ai_out["optimization"],
        "source": ai_out["source"],
        "plan_tier": plan_tier,
        "credits_deducted": res["cost"],
        "credits_remaining": res["credits_after"],
    }


@router.post("/ai/content-suggestions")
def wordpress_ai_content_suggestions(
    data: WpAiContentRequest,
    auth_ctx: dict = Depends(verify_wordpress_api_key),
    x_idempotency_key: str | None = Header(default=None),
):
    """Generate Gemini AI Content & Keyword Suggestions for a Premium WordPress user."""
    user = auth_ctx["user"]
    enforce_ai_feature_access(user, feature_key="ai_content_suggestions")

    db = get_database()
    domain = normalize_domain(data.site_url)
    plan_tier = user["subscription"]["effective_plan"]

    try:
        with credit_protected_operation(
            db,
            user["id"],
            "wordpress_ai_content_suggestions",
            source="wordpress",
            idempotency_key=x_idempotency_key,
            metadata={"site_url": data.site_url, "topic": data.topic},
        ) as res:
            ai_out = run_wp_ai_content_suggestions(
                site_url=data.site_url,
                topic=data.topic,
                current_content=data.current_content,
                target_audience=data.target_audience,
                plan_tier=plan_tier,
            )
    except HTTPException:
        raise
    except Exception as err:
        log_system_event(
            "api_error",
            f"WordPress AI content suggestions failed for {domain}: {err}",
            user_id=user["id"],
            user_email=user["email"],
            severity="error",
            source="wordpress",
            db=db,
        )
        raise HTTPException(status_code=502, detail=f"AI content suggestions failed: {str(err)}")

    _bump_connection_counters(db, user["id"], domain, ai=True)
    _record_wp_usage(
        db,
        mode="premium",
        event_type="ai_content_suggestions",
        site_id=_derive_site_id("", data.site_url),
        site_domain=domain,
        user_id=user["id"],
        plan=plan_tier,
        metadata={"credits_deducted": res["cost"]},
    )
    log_system_event(
        "ai_request",
        f"WordPress AI content suggestions completed for {domain}",
        user_id=user["id"],
        user_email=user["email"],
        source="wordpress",
        metadata={"operation": "wordpress_ai_content_suggestions", "credits_deducted": res["cost"]},
        db=db,
    )

    return {
        "message": "AI content suggestions generated successfully.",
        "suggestions": ai_out["suggestions"],
        "source": ai_out["source"],
        "plan_tier": plan_tier,
        "credits_deducted": res["cost"],
        "credits_remaining": res["credits_after"],
    }


@router.get("/credits")
def wordpress_credits(
    auth_ctx: dict = Depends(verify_wordpress_api_key),
    limit: int = Query(default=30, ge=1, le=100),
):
    """Return remaining credits and credit usage history for the connected Premium WordPress account."""
    user = auth_ctx["user"]
    enforce_wordpress_premium_access(user)

    db = get_database()
    _bump_connection_counters(db, user["id"], auth_ctx.get("site_domain", ""), ai=False)

    balance = get_credit_balance(db, user["id"])
    history = get_credit_history(db, user["id"], limit=limit, page=1)
    return {
        "plan": user["subscription"]["effective_plan"],
        "plan_name": user["subscription"]["plan_name"],
        "balance": balance,
        "history": history["transactions"],
        "total_transactions": history["total"],
    }
