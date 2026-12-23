import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from jose import jwt
from passlib.context import CryptContext
from pydantic import BaseModel, EmailStr, Field

from app.authentication.dependencies import get_current_user, hydrate_user_context
from app.config.settings import settings
from app.database.connection import get_database
from app.models.documents import create_user_document
from app.authentication.password_policy import enforce_password_policy
from app.authentication.roles import ROLE_USER, is_super_admin
from app.services.activity_log_service import log_system_event
from app.services.otp_service import issue_otp, verify_otp


router = APIRouter(prefix="/auth", tags=["Authentication"])

password_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto",
)


# -----------------------------
# Request Models
# -----------------------------

class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


# -----------------------------
# Password Functions
# -----------------------------

def hash_password(password: str):
    return password_context.hash(password)


def verify_password(password: str, hashed_password: str):
    return password_context.verify(password, hashed_password)


# -----------------------------
# JWT Token Generation
# -----------------------------

def create_access_token(user_id: str, role: str = "user"):
    expires = datetime.now(timezone.utc) + timedelta(
        minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )

    payload = {
        "sub": user_id,
        "role": role,
        "exp": expires,
    }

    return jwt.encode(
        payload,
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )


class VerifyOtpRequest(BaseModel):
    email: EmailStr
    otp: str = Field(min_length=4, max_length=10)


class ResendOtpRequest(BaseModel):
    email: EmailStr


class RegisterStartRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    company: str = Field(default="", max_length=120)


class RegisterCompleteRequest(BaseModel):
    email: EmailStr
    setup_token: str = Field(min_length=20, max_length=200)
    password: str = Field(min_length=1, max_length=200)
    confirm_password: str = Field(min_length=1, max_length=200)


SETUP_TOKEN_MINUTES = 15


def _issue_session(db, user: dict, event_type: str, message: str) -> dict:
    """Mark login time, build the hydrated user and return an access token response."""
    now = datetime.now(timezone.utc)
    db.users.update_one({"_id": user["_id"]}, {"$set": {"last_login": now}})
    user["last_login"] = now

    hydrated = hydrate_user_context(db, user)
    token = create_access_token(hydrated["id"], role=hydrated["role"])

    log_system_event(
        event_type,
        message,
        user_id=hydrated["id"],
        user_email=hydrated["email"],
        metadata={"role": hydrated["role"], "plan": hydrated["subscription"]["plan"]},
        db=db,
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": hydrated,
    }


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _as_utc(dt):
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _create_verified_user(db, name: str, email: str, password: str, company: str = "") -> dict:
    """Self-registration always creates a normal user. The super admin is
    created only with scripts/create_super_admin.py."""
    user = create_user_document(
        name=name,
        email=email,
        password_hash=hash_password(password),
        role=ROLE_USER,
        email_verified=True,
        company=company,
    )
    user["email_verified_at"] = datetime.now(timezone.utc)
    result = db.users.insert_one(user)
    user["_id"] = result.inserted_id

    log_system_event(
        "user_registration",
        f"New user account registered: {email}",
        user_id=str(result.inserted_id),
        user_email=email,
        metadata={"role": ROLE_USER},
        db=db,
    )
    return user


# -----------------------------
# Register: 3 steps
#   1. /register/start    name + email   -> OTP emailed (no account yet)
#   2. /register/verify   email + OTP    -> short-lived setup token
#   3. /register/complete token + password + confirm -> account created, logged in
# -----------------------------

@router.post("/register/start")
def register_start(data: RegisterStartRequest):
    db = get_database()
    email = data.email.lower()

    if db.users.find_one({"email": email}):
        raise HTTPException(status_code=409, detail="Email already registered. Please sign in.")

    now = datetime.now(timezone.utc)
    db.pending_registrations.update_one(
        {"email": email},
        {
            "$set": {"email": email, "name": data.name.strip(), "company": data.company.strip(), "updated_at": now},
            "$unset": {"setup_token_hash": "", "setup_expires_at": ""},
            "$setOnInsert": {"created_at": now},
        },
        upsert=True,
    )
    issue_otp(db, email, data.name)

    return {
        "message": "We sent a 6-digit code to your email.",
        "email": email,
        "otp_expiry_minutes": settings.OTP_EXPIRY_MINUTES,
        "resend_cooldown_seconds": settings.OTP_RESEND_COOLDOWN_SECONDS,
    }


@router.post("/register/verify")
def register_verify(data: VerifyOtpRequest):
    db = get_database()
    email = data.email.lower()

    pending = db.pending_registrations.find_one({"email": email})
    if not pending:
        raise HTTPException(status_code=400, detail="Registration not found. Please start again.")

    verify_otp(db, email, data.otp)

    setup_token = secrets.token_urlsafe(32)
    db.pending_registrations.update_one(
        {"_id": pending["_id"]},
        {"$set": {
            "setup_token_hash": _hash_token(setup_token),
            "setup_expires_at": datetime.now(timezone.utc) + timedelta(minutes=SETUP_TOKEN_MINUTES),
        }},
    )
    return {
        "message": "Email verified. Now create your password.",
        "setup_token": setup_token,
        "expires_in_minutes": SETUP_TOKEN_MINUTES,
    }


@router.post("/register/complete")
def register_complete(data: RegisterCompleteRequest):
    db = get_database()
    email = data.email.lower()

    pending = db.pending_registrations.find_one({"email": email})
    expires = _as_utc((pending or {}).get("setup_expires_at"))
    token_ok = (
        pending
        and pending.get("setup_token_hash")
        and hmac.compare_digest(pending["setup_token_hash"], _hash_token(data.setup_token))
        and expires
        and expires > datetime.now(timezone.utc)
    )
    if not token_ok:
        raise HTTPException(
            status_code=400,
            detail="Your verification has expired. Please start registration again.",
        )

    if data.password != data.confirm_password:
        raise HTTPException(status_code=400, detail="Passwords do not match.")
    enforce_password_policy(data.password)

    if db.users.find_one({"email": email}):
        db.pending_registrations.delete_one({"_id": pending["_id"]})
        raise HTTPException(status_code=409, detail="Email already registered. Please sign in.")

    user = _create_verified_user(
        db, pending.get("name") or email.split("@")[0], email, data.password, pending.get("company", "")
    )
    db.pending_registrations.delete_one({"_id": pending["_id"]})

    session = _issue_session(db, user, "user_login", f"User logged in: {email}")
    return {"message": "Account created successfully", **session}


@router.post("/register")
def register(data: RegisterRequest):
    """One-step registration. Only available when EMAIL_VERIFICATION_REQUIRED=false
    (local testing); otherwise the 3-step flow above must be used."""
    if settings.EMAIL_VERIFICATION_REQUIRED:
        raise HTTPException(
            status_code=400,
            detail="Email verification is required. Use /auth/register/start.",
        )

    db = get_database()
    email = data.email.lower()
    if db.users.find_one({"email": email}):
        raise HTTPException(status_code=409, detail="Email already registered")
    enforce_password_policy(data.password)

    user = _create_verified_user(db, data.name, email, data.password)
    session = _issue_session(db, user, "user_login", f"User logged in: {email}")
    return {"message": "Registration successful", **session}


# -----------------------------
# Legacy: verify accounts created by the old flow (email_verified == False)
# -----------------------------

@router.post("/verify-otp")
def verify_email_otp(data: VerifyOtpRequest):
    db = get_database()
    email_lower = data.email.lower()

    user = db.users.find_one({"email": email_lower})
    if not user or user.get("email_verified") is not False:
        raise HTTPException(status_code=400, detail="Invalid or expired verification code.")

    verify_otp(db, email_lower, data.otp)

    db.users.update_one(
        {"_id": user["_id"]},
        {"$set": {"email_verified": True, "email_verified_at": datetime.now(timezone.utc)}},
    )
    user["email_verified"] = True

    session = _issue_session(db, user, "email_verified", f"Email verified: {email_lower}")
    return {"message": "Email verified successfully", **session}


@router.post("/resend-otp")
def resend_email_otp(data: ResendOtpRequest):
    db = get_database()
    email_lower = data.email.lower()

    pending = db.pending_registrations.find_one({"email": email_lower})
    user = db.users.find_one({"email": email_lower})
    # Same answer whether or not the email exists, so emails can't be probed
    if pending and not user:
        issue_otp(db, email_lower, pending.get("name", ""))
    elif user and user.get("email_verified") is False:
        issue_otp(db, email_lower, user.get("name", ""))

    return {
        "message": "If this email is waiting for verification, a new code has been sent.",
        "resend_cooldown_seconds": settings.OTP_RESEND_COOLDOWN_SECONDS,
    }


# -----------------------------
# Login
# -----------------------------

@router.post("/login")
def login(data: LoginRequest):
    db = get_database()
    email_lower = data.email.lower()

    user = db.users.find_one({"email": email_lower})

    if not user or not verify_password(data.password, user["password_hash"]):
        log_system_event(
            "api_error",
            f"Failed login attempt for {email_lower}",
            user_email=email_lower,
            severity="warning",
            metadata={"endpoint": "/api/auth/login"},
            db=db,
        )
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password",
        )

    # OTP is only part of registration. An account whose registration was never
    # finished cannot sign in; registering again sends a fresh code.
    if user.get("email_verified") is False:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "email_not_verified",
                "message": "Your email is not verified. Please register again with this email.",
                "email": email_lower,
            },
        )

    session = _issue_session(db, user, "user_login", f"User logged in: {email_lower}")
    return {"message": "Login successful", **session}


# -----------------------------
# Current Logged-in User
# -----------------------------

@router.get("/me")
def get_me(current_user: dict = Depends(get_current_user)):
    return {
        "user": current_user,
    }


# -----------------------------
# Forgot password (email code -> new password)
# -----------------------------

class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    email: EmailStr
    otp: str = Field(min_length=4, max_length=10)
    new_password: str = Field(min_length=8, max_length=72)


_FORGOT_REPLY = "If an account exists for this email, a reset code has been sent. It expires in {m} minutes."


@router.post("/forgot-password")
def forgot_password(data: ForgotPasswordRequest):
    """Always answers the same way, so nobody can probe which emails have accounts."""
    db = get_database()
    email = data.email.lower()
    user = db.users.find_one({"email": email})
    if user and str(user.get("status") or "active").lower() == "active":
        try:
            issue_otp(db, email, user.get("name", ""), enforce_cooldown=True, purpose="reset")
            log_system_event("password_reset_requested", f"Password reset code sent to {email}",
                             user_id=str(user["_id"]), user_email=email, db=db)
        except HTTPException:
            raise  # 429 cooldown: wait before asking again
        except Exception as exc:  # SMTP failure
            log_system_event("email_error", f"Could not send reset code to {email}: {exc}",
                             user_email=email, severity="error", db=db)
            raise HTTPException(status_code=502, detail="Could not send the email right now. Please try again shortly.")
    return {"message": _FORGOT_REPLY.format(m=settings.OTP_EXPIRY_MINUTES)}


@router.post("/reset-password")
def reset_password(data: ResetPasswordRequest):
    db = get_database()
    email = data.email.lower()
    enforce_password_policy(data.new_password)
    verify_otp(db, email, data.otp, purpose="reset")
    user = db.users.find_one({"email": email})
    if not user:
        raise HTTPException(status_code=400, detail="Invalid or expired verification code.")
    db.users.update_one(
        {"_id": user["_id"]},
        {"$set": {"password_hash": hash_password(data.new_password),
                  "password_changed_at": datetime.now(timezone.utc)}},
    )
    log_system_event("password_reset", f"Password reset by email code for {email}",
                     user_id=str(user["_id"]), user_email=email, db=db)
    return {"message": "Password updated. You can now sign in with your new password."}


# -----------------------------
# Account security: change own email / password
# -----------------------------

class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=8, max_length=72)


class ChangeEmailRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_email: EmailStr
    otp: str | None = Field(default=None, min_length=4, max_length=10)


class UpdateProfileRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    company: str = Field(default="", max_length=120)


def _require_current_password(db, current_user: dict, password: str) -> dict:
    from app.database.ids import ObjectId

    user = db.users.find_one({"_id": ObjectId(current_user["id"])})
    if not user or not verify_password(password, user.get("password_hash", "")):
        log_system_event(
            "security_warning",
            f"Wrong current password on account change for {current_user['email']}",
            user_id=current_user["id"], user_email=current_user["email"], severity="warning", db=db,
        )
        raise HTTPException(status_code=401, detail="Current password is incorrect")
    return user


@router.patch("/profile")
def update_profile(data: UpdateProfileRequest, current_user: dict = Depends(get_current_user)):
    from app.database.ids import ObjectId

    db = get_database()
    profile = {"name": " ".join(data.name.split()), "company": " ".join(data.company.split())}
    if len(profile["name"]) < 2:
        raise HTTPException(status_code=400, detail="Please enter your name (2 letters or more).")
    changed = [k for k, v in profile.items() if v != (current_user.get(k) or "")]
    if changed:
        db.users.update_one({"_id": ObjectId(current_user["id"])}, {"$set": profile})
        log_system_event("profile_updated", f"{current_user['email']} updated their {' and '.join(changed)}",
                         user_id=current_user["id"], user_email=current_user["email"], db=db)
    return {"message": "Your details are saved.", "user": {**current_user, **profile}}


@router.post("/change-password")
def change_password(data: ChangePasswordRequest, current_user: dict = Depends(get_current_user)):
    db = get_database()
    user = _require_current_password(db, current_user, data.current_password)
    enforce_password_policy(data.new_password)
    if verify_password(data.new_password, user["password_hash"]):
        raise HTTPException(status_code=400, detail="New password must be different from the current one")
    db.users.update_one(
        {"_id": user["_id"]},
        {"$set": {"password_hash": hash_password(data.new_password),
                  "password_changed_at": datetime.now(timezone.utc)}},
    )
    log_system_event("password_changed", f"Password changed for {user['email']}",
                     user_id=current_user["id"], user_email=user["email"], db=db)
    return {"message": "Password updated"}


@router.post("/change-email")
def change_email(data: ChangeEmailRequest, current_user: dict = Depends(get_current_user)):
    from app.database.ids import DuplicateKeyError

    db = get_database()
    user = _require_current_password(db, current_user, data.current_password)
    new_email = data.new_email.strip().lower()
    old_email = user["email"]
    if new_email == old_email:
        raise HTTPException(status_code=400, detail="That is already your email")
    if db.users.find_one({"email": new_email}):
        raise HTTPException(status_code=409, detail="Another account already uses this email")

    # Customers prove the new address is theirs, as at sign-up. A typo must not lock them out.
    if settings.EMAIL_VERIFICATION_REQUIRED and not is_super_admin(current_user):
        if not data.otp:
            try:
                issue_otp(db, new_email, purpose="email_change")
            except HTTPException:
                raise  # 429 cooldown: wait before asking again
            except Exception as exc:  # SMTP failure
                db.email_change_codes.delete_many({"email": new_email})
                log_system_event("email_error", f"Could not send the email change code: {exc}",
                                 user_id=current_user["id"], user_email=old_email, severity="error", db=db)
                raise HTTPException(status_code=502, detail="Could not send the email right now. Please try again shortly.")
            return {"message": f"We sent a code to {new_email}. Enter it to finish.", "code_sent": True}
        verify_otp(db, new_email, data.otp, purpose="email_change")
    try:
        db.users.update_one(
            {"_id": user["_id"]},
            {"$set": {"email": new_email, "email_changed_at": datetime.now(timezone.utc)}},
        )
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Another account already uses this email")
    db.pending_registrations.delete_many({"email": new_email})
    log_system_event("email_changed", f"Login email changed from {old_email} to {new_email}",
                     user_id=current_user["id"], user_email=new_email,
                     metadata={"old_email": old_email, "new_email": new_email}, db=db)
    updated = db.users.find_one({"_id": user["_id"]})
    return {"message": "Email updated. Use the new email next time you log in.",
            "user": hydrate_user_context(db, updated)}
