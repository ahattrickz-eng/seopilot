"""API Key Management routes for connecting WordPress Premium Plugin."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.authentication.dependencies import get_current_user
from app.database.connection import get_database
from app.services.api_key_service import (
    generate_api_key,
    list_user_api_keys,
    revoke_api_key,
    rotate_api_key,
)


router = APIRouter(prefix="/api-keys", tags=["API Key Management"])


class GenerateApiKeyRequest(BaseModel):
    name: str = Field(default="WordPress Plugin Key", min_length=2, max_length=100)
    allowed_domain: str = Field(default="", max_length=255)
    expires_in_days: int | None = Field(default=None, ge=1, le=730)


@router.post("/generate")
def create_api_key(
    data: GenerateApiKeyRequest,
    current_user: dict = Depends(get_current_user),
):
    """Generate a new API key (Professional / Business plans only). Plaintext returned once."""
    db = get_database()
    created = generate_api_key(
        db,
        current_user,
        name=data.name,
        allowed_domain=data.allowed_domain,
        expires_in_days=data.expires_in_days,
    )
    return {
        "message": "API key generated successfully. Copy and store it safely — it will not be shown again.",
        "api_key": created["api_key"],
        "key": created["key"],
    }


@router.get("")
@router.get("/")
def get_api_keys(current_user: dict = Depends(get_current_user)):
    """List all API keys and connected WordPress sites for the authenticated user."""
    db = get_database()
    keys = list_user_api_keys(db, current_user["id"])
    connections = list(
        db.wordpress_connections.find({"user_id": current_user["id"]}).sort("updated_at", -1)
    )
    serialized_connections = [
        {
            "id": str(c["_id"]),
            "site_url": c.get("site_url", ""),
            "site_domain": c.get("site_domain", ""),
            "site_name": c.get("site_name", ""),
            "wp_version": c.get("wp_version", ""),
            "plugin_version": c.get("plugin_version", ""),
            "status": c.get("status", "connected"),
            "plan": c.get("plan", ""),
            "api_requests": int(c.get("api_requests", 0)),
            "ai_requests": int(c.get("ai_requests", 0)),
            "connected_at": c.get("connected_at"),
            "last_seen_at": c.get("last_seen_at"),
        }
        for c in connections
    ]
    return {
        "api_keys": keys,
        "wordpress_connections": serialized_connections,
    }


@router.post("/{key_id}/rotate")
def rotate_key(
    key_id: str,
    current_user: dict = Depends(get_current_user),
):
    """Rotate an API key (revokes old key and returns a new replacement key)."""
    db = get_database()
    rotated = rotate_api_key(db, current_user, key_id)
    return {
        "message": "API key rotated successfully. Update your WordPress plugin with the new key.",
        "api_key": rotated["api_key"],
        "key": rotated["key"],
    }


@router.delete("/{key_id}")
def delete_api_key(
    key_id: str,
    current_user: dict = Depends(get_current_user),
):
    """Revoke an API key immediately."""
    db = get_database()
    revoked = revoke_api_key(db, current_user, key_id)
    return {
        "message": "API key revoked successfully.",
        "key": revoked,
    }
