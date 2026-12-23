"""Module: documents. Add implementation here."""

from datetime import datetime, timezone


def current_time():
    return datetime.now(timezone.utc)


def create_user_document(
    name: str,
    email: str,
    password_hash: str,
    role: str = "user",
    email_verified: bool = True,
    company: str = "",
):
    now = current_time()
    return {
        "name": name,
        "company": (company or "").strip(),
        "email": email.lower(),
        "password_hash": password_hash,
        "role": role,
        "email_verified": email_verified,
        "status": "active",
        "subscription": {
            "plan": "basic",
            "status": "active",
            "billing_cycle": "free",
            "started_at": now,
            "expires_at": None,
        },
        "credits": {
            "initial": 0,
            "used": 0,
            "remaining": 0,
        },
        "last_login": now,
        "created_at": now,
    }


def create_website_document(
    user_id: str,
    name: str,
    url: str
):
    return {
        "user_id": user_id,
        "name": name,
        "url": url,
        "status": "active",
        "created_at": current_time()
    }


def create_report_document(
    user_id: str,
    website_id: str,
    audit_result: dict
):
    return {
        "user_id": user_id,
        "website_id": website_id,
        "score": audit_result.get("score", 0),
        "grade": audit_result.get("grade", "Unknown"),
        "pages_scanned": audit_result.get(
            "pages_scanned", 0
        ),
        "issues": audit_result.get("issues", []),
        "keywords": audit_result.get("keywords", []),
        "summary": audit_result.get("summary", {}),
        "created_at": current_time()
    }
