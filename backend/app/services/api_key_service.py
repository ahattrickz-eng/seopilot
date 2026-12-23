"""Secure API Key generation, hashing, revocation, rotation, expiration, and domain validation."""

from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from typing import Any
from urllib.parse import urlparse

from app.database.ids import ObjectId
from app.database.ids import InvalidId
from fastapi import Header, HTTPException, Request, status

from app.authentication.dependencies import hydrate_user_context
from app.config.settings import settings
from app.database.connection import get_database
from app.services.activity_log_service import log_system_event
from app.services.rate_limiter import rate_limiter
from app.services.subscription_service import enforce_wordpress_premium_access


KEY_PREFIX_TAG = "sp_live_"


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def normalize_domain(value: str | None) -> str:
    """Extract canonical lowercase domain without scheme, port, or leading www."""
    if not value:
        return ""
    raw = value.strip().lower()
    if not raw:
        return ""
    if "://" not in raw:
        raw = f"https://{raw}"
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def serialize_api_key(doc: dict) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    expires_at = _as_utc(doc.get("expires_at"))
    computed_status = doc.get("status", "active")
    if computed_status == "active" and expires_at and expires_at <= now:
        computed_status = "expired"

    return {
        "id": str(doc["_id"]),
        "name": doc.get("name", "WordPress Key"),
        "key_prefix": doc.get("key_prefix", ""),
        "allowed_domain": doc.get("allowed_domain", ""),
        "status": computed_status,
        "created_at": doc.get("created_at"),
        "expires_at": doc.get("expires_at"),
        "last_used_at": doc.get("last_used_at"),
        "revoked_at": doc.get("revoked_at"),
        "usage_count": int(doc.get("usage_count", 0)),
    }


def generate_api_key(
    db,
    user: dict,
    *,
    name: str = "WordPress Plugin Key",
    allowed_domain: str = "",
    expires_in_days: int | None = None,
) -> dict[str, Any]:
    """Generate a new hashed API key for a Professional or Business user. Returns plaintext ONCE."""
    enforce_wordpress_premium_access(user)

    active_count = db.api_keys.count_documents({
        "user_id": user["id"],
        "status": "active",
    })
    max_keys = max(1, int(settings.API_KEY_MAX_ACTIVE_PER_USER))
    if active_count >= max_keys:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Maximum active API keys reached ({max_keys}). Revoke an unused key first.",
        )

    raw_secret = f"{KEY_PREFIX_TAG}{secrets.token_urlsafe(32)}"
    key_hash = hash_api_key(raw_secret)
    key_prefix = f"{raw_secret[:14]}...{raw_secret[-4:]}"

    days = int(expires_in_days if expires_in_days is not None else settings.API_KEY_DEFAULT_EXPIRY_DAYS)
    days = max(1, min(days, 730))
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=days)
    domain = normalize_domain(allowed_domain)

    doc = {
        "user_id": user["id"],
        "user_email": user["email"],
        "name": (name or "WordPress Plugin Key").strip()[:100],
        "key_hash": key_hash,
        "key_prefix": key_prefix,
        "allowed_domain": domain,
        "status": "active",
        "usage_count": 0,
        "created_at": now,
        "expires_at": expires_at,
        "last_used_at": None,
        "revoked_at": None,
    }
    res = db.api_keys.insert_one(doc)
    doc["_id"] = res.inserted_id

    log_system_event(
        "api_key_event",
        f"Generated API key '{doc['name']}' ({key_prefix})",
        user_id=user["id"],
        user_email=user["email"],
        metadata={"key_id": str(res.inserted_id), "allowed_domain": domain, "expires_at": expires_at.isoformat()},
        db=db,
    )

    return {
        "api_key": raw_secret,
        "key": serialize_api_key(doc),
    }


def list_user_api_keys(db, user_id: str) -> list[dict[str, Any]]:
    docs = list(db.api_keys.find({"user_id": user_id}).sort("created_at", -1))
    return [serialize_api_key(d) for d in docs]


def revoke_api_key(db, user: dict, key_id: str) -> dict[str, Any]:
    try:
        oid = ObjectId(key_id)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="Invalid API key ID")

    existing = db.api_keys.find_one({"_id": oid, "user_id": user["id"]})
    if not existing:
        raise HTTPException(status_code=404, detail="API key not found")

    now = datetime.now(timezone.utc)
    db.api_keys.update_one(
        {"_id": oid},
        {"$set": {"status": "revoked", "revoked_at": now}},
    )
    # Mark any WordPress connections using this key as disconnected
    db.wordpress_connections.update_many(
        {"api_key_id": key_id, "user_id": user["id"]},
        {"$set": {"status": "disconnected", "disconnected_at": now}},
    )

    log_system_event(
        "api_key_event",
        f"Revoked API key '{existing.get('name', '')}' ({existing.get('key_prefix', '')})",
        user_id=user["id"],
        user_email=user["email"],
        metadata={"key_id": key_id},
        db=db,
    )

    existing["status"] = "revoked"
    existing["revoked_at"] = now
    return serialize_api_key(existing)


def rotate_api_key(db, user: dict, key_id: str) -> dict[str, Any]:
    """Revoke an existing API key and generate a fresh replacement preserving name & domain."""
    try:
        oid = ObjectId(key_id)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="Invalid API key ID")

    existing = db.api_keys.find_one({"_id": oid, "user_id": user["id"]})
    if not existing:
        raise HTTPException(status_code=404, detail="API key not found")

    revoke_api_key(db, user, key_id)
    return generate_api_key(
        db,
        user,
        name=existing.get("name", "WordPress Plugin Key"),
        allowed_domain=existing.get("allowed_domain", ""),
    )


def _extract_raw_api_key(
    x_seopilot_api_key: str | None,
    authorization: str | None,
) -> str:
    if x_seopilot_api_key and x_seopilot_api_key.strip():
        return x_seopilot_api_key.strip()
    if authorization and authorization.strip():
        parts = authorization.strip().split(" ", 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            return parts[1].strip()
    return ""


def verify_wordpress_api_key(
    request: Request,
    x_seopilot_api_key: str | None = Header(default=None, alias="X-SEOPilot-API-Key"),
    authorization: str | None = Header(default=None, alias="Authorization"),
    x_seopilot_site_url: str | None = Header(default=None, alias="X-SEOPilot-Site-URL"),
) -> dict[str, Any]:
    """Authenticate a WordPress Premium API key against MySQL and verify active subscription."""
    db = get_database()

    # Enforce HTTPS in production environments
    if settings.ENVIRONMENT.lower() == "production" and settings.WP_REQUIRE_HTTPS_IN_PRODUCTION:
        proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "").lower()
        if proto != "https":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="HTTPS is required for SEOPilot API key authentication.",
            )

    raw_key = _extract_raw_api_key(x_seopilot_api_key, authorization)
    if not raw_key or not raw_key.startswith(KEY_PREFIX_TAG):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid SEOPilot API key.",
        )

    key_hash = hash_api_key(raw_key)
    key_doc = db.api_keys.find_one({"key_hash": key_hash})

    if not key_doc:
        log_system_event(
            "api_error",
            "Rejected unknown WordPress API key",
            severity="warning",
            source="wordpress",
            metadata={"endpoint": str(request.url.path)},
            db=db,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key.",
        )

    if key_doc.get("status") != "active":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This API key has been revoked or deactivated.",
        )

    now = datetime.now(timezone.utc)
    expires_at = _as_utc(key_doc.get("expires_at"))
    if expires_at and expires_at <= now:
        db.api_keys.update_one({"_id": key_doc["_id"]}, {"$set": {"status": "expired"}})
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This API key has expired. Rotate or generate a new key in your SEOPilot dashboard.",
        )

    # Rate-limit per API key
    rate_limiter.check(
        f"wp_key:{str(key_doc['_id'])}",
        max_requests=max(5, int(settings.WP_PREMIUM_RATE_LIMIT_PER_MIN)),
        window_seconds=60,
    )

    # Domain verification if the key is bound to a specific domain
    allowed_domain = normalize_domain(key_doc.get("allowed_domain"))
    request_domain = normalize_domain(x_seopilot_site_url)
    if allowed_domain and request_domain and allowed_domain != request_domain:
        log_system_event(
            "api_error",
            f"WordPress domain mismatch: expected {allowed_domain}, got {request_domain}",
            user_id=key_doc.get("user_id"),
            severity="warning",
            source="wordpress",
            metadata={"key_id": str(key_doc["_id"])},
            db=db,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"This API key is restricted to domain '{allowed_domain}'.",
        )

    # Load and validate owning user & active subscription (never trust client-supplied plan!)
    try:
        user_doc = db.users.find_one({"_id": ObjectId(key_doc["user_id"])})
    except (InvalidId, TypeError):
        user_doc = None

    if not user_doc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account associated with API key not found.")

    user = hydrate_user_context(db, user_doc)

    # Update usage metrics on key
    db.api_keys.update_one(
        {"_id": key_doc["_id"]},
        {"$set": {"last_used_at": now}, "$inc": {"usage_count": 1}},
    )

    return {
        "user": user,
        "api_key": serialize_api_key(key_doc),
        "api_key_id": str(key_doc["_id"]),
        "site_domain": request_domain or allowed_domain,
    }
