"""Authentication and role-based authorization dependencies."""

from app.database.ids import ObjectId
from app.database.ids import InvalidId
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.authentication.jwt_handler import decode_access_token
from app.authentication.roles import is_super_admin, normalize_role
from app.database.connection import get_database
from app.services.subscription_service import (
    ensure_user_saas_fields,
    evaluate_subscription,
)


security = HTTPBearer()


def hydrate_user_context(db, user_doc: dict) -> dict:
    """Normalize a stored user record into a safe request-scoped user dict."""
    user_doc = ensure_user_saas_fields(db, user_doc)

    if str(user_doc.get("status", "active")).lower() == "suspended":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account has been suspended. Please contact support.",
        )

    sub_info = evaluate_subscription(user_doc)
    credits = user_doc.get("credits") or {"initial": 0, "used": 0, "remaining": 0}

    return {
        "id": str(user_doc["_id"]),
        "name": user_doc["name"],
        "email": user_doc["email"],
        "company": user_doc.get("company", ""),
        "role": normalize_role(user_doc.get("role")),
        "email_verified": user_doc.get("email_verified", True) is not False,
        "status": str(user_doc.get("status") or "active").lower(),
        "subscription": sub_info,
        "credits": {
            "initial": int(credits.get("initial", 0)),
            "used": int(credits.get("used", 0)),
            "remaining": max(0, int(credits.get("remaining", 0))),
        },
        "last_login": user_doc.get("last_login"),
        "created_at": user_doc.get("created_at"),
    }


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    token = credentials.credentials
    user_id = decode_access_token(token)

    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )

    db = get_database()

    try:
        user_object_id = ObjectId(user_id)
    except (InvalidId, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user token",
        )

    user = db.users.find_one({"_id": user_object_id})

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )

    return hydrate_user_context(db, user)


def require_super_admin(
    current_user: dict = Depends(get_current_user),
):
    """Strict backend RBAC guard: only users with role == 'super_admin' may access Admin APIs."""
    if not is_super_admin(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super admin authorization required to access this resource.",
        )
    return current_user
