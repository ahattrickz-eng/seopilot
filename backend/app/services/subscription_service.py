"""Centralized Subscription & Pricing Plan management service.

Supports configurable plan limits, credit allocations, active/expiration validation,
quota enforcement (websites, reports), and plan upgrades with full backward compatibility
for legacy users.
"""

from datetime import datetime, timedelta, timezone
from typing import Any

from app.database.ids import ObjectId
from fastapi import HTTPException, status

from app.authentication.roles import ROLE_USER, is_super_admin, normalize_role
from app.config.settings import settings
from app.services.activity_log_service import log_system_event


PLAN_BASIC = "basic"
PLAN_PROFESSIONAL = "professional"
PLAN_BUSINESS = "business"

VALID_PLANS = {PLAN_BASIC, PLAN_PROFESSIONAL, PLAN_BUSINESS}
PAID_PLANS = {PLAN_PROFESSIONAL, PLAN_BUSINESS}


def get_credit_costs() -> dict[str, int]:
    """Return configurable credit cost table for every premium AI operation."""
    return {
        "ai_recommendations": max(1, int(settings.CREDIT_COST_AI_RECOMMENDATIONS)),
        "ai_solve": max(1, int(settings.CREDIT_COST_AI_SOLVE)),
        "ai_ask": max(1, int(settings.CREDIT_COST_AI_ASK)),
        "ai_fix_code": max(1, int(settings.CREDIT_COST_AI_FIX_CODE)),
        "ai_analyze_code": max(1, int(settings.CREDIT_COST_AI_ANALYZE_CODE)),
        "wordpress_ai_recommendations": max(1, int(settings.CREDIT_COST_WP_AI_RECOMMENDATIONS)),
        "wordpress_ai_optimization": max(1, int(settings.CREDIT_COST_WP_AI_OPTIMIZATION)),
        "wordpress_ai_content_suggestions": max(1, int(settings.CREDIT_COST_WP_AI_CONTENT)),
    }


def get_plan_catalog() -> dict[str, dict[str, Any]]:
    """Return full configurable plan definitions (prices/limits are admin-editable)."""
    catalog = {
        PLAN_BASIC: {
            "id": PLAN_BASIC,
            "name": "Basic",
            "badge": "Free",
            "price_monthly": 0,
            "price_annual": 0,
            "initial_credits": int(settings.PLAN_BASIC_INITIAL_CREDITS),
            "max_websites": int(settings.PLAN_BASIC_MAX_WEBSITES),
            "max_reports": int(settings.PLAN_BASIC_MAX_REPORTS),
            "max_crawl_pages": int(settings.PLAN_BASIC_MAX_CRAWL_PAGES),
            "description": "Essential SEO analysis and reporting for personal websites.",
            "features": {
                "standard_seo_analysis": True,
                "seo_issue_detection": True,
                "report_generation": True,
                "report_download": True,
                "premium_seo_reports": False,
                "advanced_seo_reports": False,
                "ai_recommendations": False,
                "ai_seo_optimization": False,
                "ai_content_suggestions": False,
                "premium_ai_tools": False,
                "wordpress_premium_integration": False,
                "credit_usage_history": False,
            },
            "highlights": [
                f"Up to {settings.PLAN_BASIC_MAX_WEBSITES} registered websites",
                f"Up to {settings.PLAN_BASIC_MAX_REPORTS} SEO reports",
                "Standard SEO Analysis & Issue Detection",
                "Report Generation & Download (PDF/CSV)",
                "No AI features or AI credits",
            ],
        },
        PLAN_PROFESSIONAL: {
            "id": PLAN_PROFESSIONAL,
            "name": "Professional",
            "badge": "Most Popular",
            "price_monthly": int(settings.PLAN_PRO_PRICE_MONTHLY),
            "price_annual": int(settings.PLAN_PRO_PRICE_ANNUAL),
            "initial_credits": int(settings.PLAN_PRO_INITIAL_CREDITS),
            "max_websites": int(settings.PLAN_PRO_MAX_WEBSITES),
            "max_reports": int(settings.PLAN_PRO_MAX_REPORTS),
            "max_crawl_pages": int(settings.PLAN_PRO_MAX_CRAWL_PAGES),
            "description": "AI-powered SEO recommendations, optimization, and WordPress integration.",
            "features": {
                "standard_seo_analysis": True,
                "seo_issue_detection": True,
                "report_generation": True,
                "report_download": True,
                "premium_seo_reports": True,
                "advanced_seo_reports": False,
                "ai_recommendations": True,
                "ai_seo_optimization": True,
                "ai_content_suggestions": True,
                "premium_ai_tools": True,
                "wordpress_premium_integration": True,
                "credit_usage_history": True,
            },
            "highlights": [
                f"{settings.PLAN_PRO_INITIAL_CREDITS} Initial AI Credits",
                f"Up to {settings.PLAN_PRO_MAX_WEBSITES} registered websites",
                "Unlimited Premium SEO Reports",
                "AI Recommendations, Optimization & Content Suggestions",
                "WordPress Premium Plugin Integration",
                "Full Credit Usage History",
            ],
        },
        PLAN_BUSINESS: {
            "id": PLAN_BUSINESS,
            "name": "Business",
            "badge": "Best Value",
            "price_monthly": int(settings.PLAN_BUSINESS_PRICE_MONTHLY),
            "price_annual": int(settings.PLAN_BUSINESS_PRICE_ANNUAL),
            "initial_credits": int(settings.PLAN_BUSINESS_INITIAL_CREDITS),
            "max_websites": int(settings.PLAN_BUSINESS_MAX_WEBSITES),
            "max_reports": int(settings.PLAN_BUSINESS_MAX_REPORTS),
            "max_crawl_pages": int(settings.PLAN_BUSINESS_MAX_CRAWL_PAGES),
            "description": "High-volume AI SEO automation and advanced reporting for teams & agencies.",
            "features": {
                "standard_seo_analysis": True,
                "seo_issue_detection": True,
                "report_generation": True,
                "report_download": True,
                "premium_seo_reports": True,
                "advanced_seo_reports": True,
                "ai_recommendations": True,
                "ai_seo_optimization": True,
                "ai_content_suggestions": True,
                "premium_ai_tools": True,
                "wordpress_premium_integration": True,
                "credit_usage_history": True,
            },
            "highlights": [
                f"{settings.PLAN_BUSINESS_INITIAL_CREDITS} Initial AI Credits",
                f"Up to {settings.PLAN_BUSINESS_MAX_WEBSITES} registered websites",
                "All Professional Features + Advanced SEO Reports",
                "Full Premium AI Access & Advanced Recommendations",
                "WordPress Premium Integration (Multi-Site)",
                "Unlimited Page Crawl Depth",
            ],
        },
    }
    currency = str(settings.CURRENCY or "USD").upper()
    for plan in catalog.values():
        plan["currency"] = currency
    return catalog


def get_plan_config(plan_id: str | None) -> dict[str, Any]:
    catalog = get_plan_catalog()
    key = str(plan_id or PLAN_BASIC).strip().lower()
    return catalog.get(key, catalog[PLAN_BASIC])


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def evaluate_subscription(user_doc: dict) -> dict[str, Any]:
    """Resolve effective subscription status, handling expiration and legacy users safely."""
    sub = dict(user_doc.get("subscription") or {})
    raw_plan = str(sub.get("plan") or PLAN_BASIC).strip().lower()
    if raw_plan not in VALID_PLANS:
        raw_plan = PLAN_BASIC

    raw_status = str(sub.get("status") or "active").strip().lower()
    expires_at = _as_utc(sub.get("expires_at"))
    now = datetime.now(timezone.utc)

    is_expired = False
    if raw_plan in PAID_PLANS and expires_at is not None and expires_at <= now:
        is_expired = True
        raw_status = "expired"

    is_active = raw_status == "active" and not is_expired
    effective_plan = raw_plan if (raw_plan == PLAN_BASIC or is_active) else PLAN_BASIC
    plan_cfg = get_plan_config(effective_plan)

    return {
        "plan": raw_plan,
        "effective_plan": effective_plan,
        "plan_name": get_plan_config(raw_plan)["name"],
        "status": raw_status,
        "is_active": is_active,
        "is_expired": is_expired,
        "billing_cycle": sub.get("billing_cycle") or ("free" if raw_plan == PLAN_BASIC else "monthly"),
        "started_at": sub.get("started_at") or user_doc.get("created_at"),
        "expires_at": sub.get("expires_at"),
        "limits": {
            "max_websites": plan_cfg["max_websites"],
            "max_reports": plan_cfg["max_reports"],
            "max_crawl_pages": plan_cfg["max_crawl_pages"],
            "initial_credits": plan_cfg["initial_credits"],
        },
        "features": plan_cfg["features"],
    }


def ensure_user_saas_fields(db, user_doc: dict) -> dict:
    """Backfill role, status, subscription, and credits on legacy user docs transparently."""
    updates: dict[str, Any] = {}
    now = datetime.now(timezone.utc)

    current_role = user_doc.get("role")
    if not current_role:
        updates["role"] = ROLE_USER
    elif normalize_role(current_role) != current_role:
        # Upgrade legacy roles (e.g. "developer" -> "super_admin") in place
        updates["role"] = normalize_role(current_role)

    if "status" not in user_doc or not user_doc.get("status"):
        updates["status"] = "active"

    if "subscription" not in user_doc or not isinstance(user_doc.get("subscription"), dict):
        updates["subscription"] = {
            "plan": PLAN_BASIC,
            "status": "active",
            "billing_cycle": "free",
            "started_at": user_doc.get("created_at") or now,
            "expires_at": None,
        }

    if "credits" not in user_doc or not isinstance(user_doc.get("credits"), dict):
        updates["credits"] = {
            "initial": 0,
            "used": 0,
            "remaining": 0,
        }

    if updates and user_doc.get("_id") is not None:
        db.users.update_one({"_id": user_doc["_id"]}, {"$set": updates})
        user_doc = {**user_doc, **updates}

    return user_doc


def enforce_website_limit(db, user: dict) -> None:
    """Verify the user has not exceeded their configured subscription website limit."""
    if is_super_admin(user):
        return

    sub = user.get("subscription") or {}
    limits = sub.get("limits") or get_plan_config(sub.get("effective_plan"))
    max_websites = int(limits.get("max_websites", settings.PLAN_BASIC_MAX_WEBSITES))

    if max_websites <= 0:
        return

    current_count = db.websites.count_documents({"user_id": user["id"]})
    if current_count >= max_websites:
        plan_name = sub.get("plan_name") or "Basic"
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Website limit reached ({current_count}/{max_websites}) on your {plan_name} plan. "
                "Upgrade to Professional or Business to register more websites."
            ),
        )


def enforce_report_limit(db, user: dict) -> None:
    """Verify the user has not exceeded their configured subscription report limit."""
    if is_super_admin(user):
        return

    sub = user.get("subscription") or {}
    limits = sub.get("limits") or get_plan_config(sub.get("effective_plan"))
    max_reports = int(limits.get("max_reports", settings.PLAN_BASIC_MAX_REPORTS))

    if max_reports <= 0:
        return

    current_count = db.reports.count_documents({"user_id": user["id"]})
    if current_count >= max_reports:
        plan_name = sub.get("plan_name") or "Basic"
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"SEO report limit reached ({current_count}/{max_reports}) on your {plan_name} plan. "
                "Upgrade to Professional or Business for unlimited SEO reports."
            ),
        )


def enforce_ai_feature_access(user: dict, feature_key: str = "ai_recommendations") -> None:
    """Ensure the user has an active Professional or Business subscription permitting AI tools."""
    sub = user.get("subscription") or {}
    if sub.get("is_expired"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your subscription has expired. Renew your Professional or Business plan to regain AI access.",
        )

    effective_plan = sub.get("effective_plan") or PLAN_BASIC
    features = sub.get("features") or get_plan_config(effective_plan)["features"]

    if effective_plan not in PAID_PLANS or not features.get(feature_key, False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "AI features are not available on the Basic (Free) plan. "
                "Upgrade to Professional or Business to unlock AI SEO tools."
            ),
        )


def enforce_wordpress_premium_access(user: dict) -> None:
    """Ensure the user has an active paid subscription with WordPress Premium integration."""
    enforce_ai_feature_access(user, feature_key="wordpress_premium_integration")


def activate_subscription(
    db,
    user_id: str,
    target_plan: str,
    billing_cycle: str = "monthly",
) -> dict[str, Any]:
    """Upgrade or switch a user's subscription plan and allocate configured plan credits."""
    plan_key = str(target_plan or "").strip().lower()
    if plan_key not in VALID_PLANS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid subscription plan '{target_plan}'. Choose basic, professional, or business.",
        )

    cycle = str(billing_cycle or "monthly").strip().lower()
    if cycle not in ("monthly", "annual", "free"):
        cycle = "monthly"

    user_oid = ObjectId(user_id)
    user_doc = db.users.find_one({"_id": user_oid})
    if not user_doc:
        raise HTTPException(status_code=404, detail="User not found")

    user_doc = ensure_user_saas_fields(db, user_doc)
    plan_cfg = get_plan_config(plan_key)
    now = datetime.now(timezone.utc)

    duration_days = 365 if cycle == "annual" else 30
    expires_at = None if plan_key == PLAN_BASIC else now + timedelta(days=duration_days)
    effective_cycle = "free" if plan_key == PLAN_BASIC else cycle

    old_credits = user_doc.get("credits") or {"initial": 0, "used": 0, "remaining": 0}
    credits_before = int(old_credits.get("remaining", 0))
    old_used = int(old_credits.get("used", 0))
    old_initial = int(old_credits.get("initial", 0))

    granted_credits = int(plan_cfg["initial_credits"])
    if plan_key == PLAN_BASIC:
        new_remaining = 0
        new_initial = old_initial
        credit_delta = 0
    else:
        # Allocate plan initial credits (preserve any existing unused balance on upgrade)
        new_remaining = credits_before + granted_credits
        new_initial = old_initial + granted_credits
        credit_delta = granted_credits

    new_sub = {
        "plan": plan_key,
        "status": "active",
        "billing_cycle": effective_cycle,
        "started_at": now,
        "expires_at": expires_at,
    }
    new_credits = {
        "initial": new_initial,
        "used": old_used,
        "remaining": new_remaining,
    }

    db.users.update_one(
        {"_id": user_oid},
        {"$set": {"subscription": new_sub, "credits": new_credits}},
    )

    if credit_delta > 0:
        db.credit_transactions.insert_one({
            "user_id": user_id,
            "user_email": user_doc.get("email", ""),
            "operation_name": f"subscription_grant_{plan_key}",
            "transaction_type": "credit_grant",
            "credits_before": credits_before,
            "credits_deducted": 0,
            "credits_added": credit_delta,
            "credits_after": new_remaining,
            "status": "completed",
            "source": "web",
            "metadata": {"plan": plan_key, "billing_cycle": effective_cycle},
            "created_at": now,
        })

    log_system_event(
        "subscription_change",
        f"User switched to {plan_cfg['name']} plan ({effective_cycle})",
        user_id=user_id,
        user_email=user_doc.get("email"),
        metadata={
            "plan": plan_key,
            "billing_cycle": effective_cycle,
            "credits_granted": credit_delta,
            "credits_remaining": new_remaining,
        },
        db=db,
    )

    updated_doc = db.users.find_one({"_id": user_oid})
    return {
        "subscription": evaluate_subscription(updated_doc),
        "credits": updated_doc.get("credits", new_credits),
    }
