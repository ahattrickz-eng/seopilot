"""Centralized MySQL system activity & audit log service for Developer Monitoring."""

from datetime import datetime, timezone
from typing import Any

from app.database.connection import get_database
from app.utils.logger import logger


VALID_EVENT_TYPES = {
    "user_login",
    "user_registration",
    "website_registration",
    "seo_audit",
    "ai_request",
    "credit_transaction",
    "wordpress_connection",
    "wordpress_free_usage",
    "subscription_change",
    "api_key_event",
    "api_error",
}


def log_system_event(
    event_type: str,
    message: str,
    *,
    user_id: str | None = None,
    user_email: str | None = None,
    severity: str = "info",
    source: str = "web",
    metadata: dict[str, Any] | None = None,
    db=None,
) -> None:
    """Persist an auditable system event into the MySQL `system_logs` table safely without crashing callers."""
    try:
        database = db if db is not None else get_database()
        doc = {
            "event_type": event_type,
            "message": message,
            "user_id": user_id,
            "user_email": user_email,
            "severity": severity,
            "source": source,
            "metadata": metadata or {},
            "created_at": datetime.now(timezone.utc),
        }
        database.system_logs.insert_one(doc)
    except Exception as err:
        logger.debug("Failed to persist system log (%s): %s", event_type, err)


def serialize_log(doc: dict) -> dict:
    return {
        "id": str(doc["_id"]),
        "event_type": doc.get("event_type", ""),
        "message": doc.get("message", ""),
        "user_id": doc.get("user_id"),
        "user_email": doc.get("user_email"),
        "severity": doc.get("severity", "info"),
        "source": doc.get("source", "web"),
        "metadata": doc.get("metadata") or {},
        "created_at": doc.get("created_at"),
    }
