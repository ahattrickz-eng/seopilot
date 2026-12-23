"""Email OTP generation, delivery and verification (registration and password reset)."""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status

from app.config.settings import settings
from app.services.email_service import send_email_change_code, send_otp_email, send_password_reset_email

# Each purpose has its own store so a sign-up code never unlocks a password reset.
_STORES = {"register": "email_otps", "reset": "password_resets", "email_change": "email_change_codes"}
_SENDERS = {"register": send_otp_email, "reset": send_password_reset_email, "email_change": send_email_change_code}


def _store(db, purpose: str):
    return db[_STORES[purpose]]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _hash_otp(email: str, otp: str) -> str:
    key = settings.JWT_SECRET_KEY.encode("utf-8")
    return hmac.new(key, f"{email.lower()}:{otp}".encode("utf-8"), hashlib.sha256).hexdigest()


def _generate_otp() -> str:
    length = max(4, int(settings.OTP_LENGTH))
    return "".join(secrets.choice("0123456789") for _ in range(length))


def seconds_until_resend(db, email: str, purpose: str = "register") -> int:
    """Seconds left before another OTP may be sent to this email (0 = can send now)."""
    record = _store(db, purpose).find_one({"email": email.lower()})
    if not record:
        return 0
    sent_at = _as_utc(record.get("sent_at"))
    if not sent_at:
        return 0
    elapsed = (_now() - sent_at).total_seconds()
    return max(0, int(settings.OTP_RESEND_COOLDOWN_SECONDS - elapsed))


def issue_otp(db, email: str, name: str = "", enforce_cooldown: bool = True, purpose: str = "register") -> None:
    """Create a fresh OTP for the email (replacing any previous one) and send it."""
    email = email.lower()
    if enforce_cooldown:
        wait = seconds_until_resend(db, email, purpose)
        if wait > 0:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Please wait {wait} seconds before requesting a new code.",
            )

    otp = _generate_otp()
    now = _now()
    _store(db, purpose).update_one(
        {"email": email},
        {"$set": {
            "email": email,
            "otp_hash": _hash_otp(email, otp),
            "expires_at": now + timedelta(minutes=settings.OTP_EXPIRY_MINUTES),
            "attempts": 0,
            "sent_at": now,
        }},
        upsert=True,
    )
    _SENDERS[purpose](email, name, otp)


def verify_otp(db, email: str, otp: str, purpose: str = "register") -> None:
    """Validate an OTP. Raises HTTPException on failure; deletes the OTP on success."""
    email = email.lower()
    store = _store(db, purpose)
    record = store.find_one({"email": email})
    invalid = HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Invalid or expired verification code.",
    )
    if not record:
        raise invalid

    expires_at = _as_utc(record.get("expires_at"))
    if not expires_at or expires_at < _now():
        store.delete_one({"_id": record["_id"]})
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verification code has expired. Please request a new one.",
        )

    if int(record.get("attempts", 0)) >= settings.OTP_MAX_ATTEMPTS:
        store.delete_one({"_id": record["_id"]})
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many wrong attempts. Please request a new code.",
        )

    expected = record.get("otp_hash", "")
    if not hmac.compare_digest(expected, _hash_otp(email, str(otp).strip())):
        store.update_one({"_id": record["_id"]}, {"$inc": {"attempts": 1}})
        raise invalid

    store.delete_one({"_id": record["_id"]})
