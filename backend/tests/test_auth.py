"""Authentication building blocks: password rules, hashing, JWT tokens, roles, OTP hashing."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from jose import jwt

from app.authentication.jwt_handler import decode_access_token
from app.authentication.password_policy import enforce_password_policy, password_problems
from app.authentication.roles import ROLE_SUPER_ADMIN, ROLE_USER, is_super_admin, normalize_role
from app.config.settings import settings
from app.routers.auth_routes import create_access_token, hash_password, verify_password
from app.services.otp_service import _generate_otp, _hash_otp


# ---------- Password policy ----------

@pytest.mark.parametrize("password", ["Password1!", "Seo@2026x", "Zz9#abcd", "Kumar@123"])
def test_strong_passwords_pass(password):
    assert password_problems(password) == []
    enforce_password_policy(password)  # does not raise


@pytest.mark.parametrize("password, missing", [
    ("Ab1!", "at least 8 characters"),
    ("password1!", "1 capital letter"),
    ("Password!!", "1 number"),
    ("Password12", "1 symbol"),
    ("", "at least 8 characters"),
])
def test_weak_passwords_report_what_is_missing(password, missing):
    assert missing in password_problems(password)
    with pytest.raises(HTTPException) as exc:
        enforce_password_policy(password)
    assert exc.value.status_code == 400


def test_password_over_bcrypt_limit_rejected():
    assert "at most 72 characters" in password_problems("A1!" + "a" * 80)


# ---------- Hashing ----------

def test_password_hash_roundtrip():
    hashed = hash_password("Password1!")
    assert hashed != "Password1!"
    assert verify_password("Password1!", hashed)
    assert not verify_password("password1!", hashed)


# ---------- JWT ----------

def test_access_token_roundtrip():
    token = create_access_token("user-123", role="super_admin")
    assert decode_access_token(token) == "user-123"
    payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    assert payload["role"] == "super_admin"


def test_tampered_or_expired_token_rejected():
    token = create_access_token("user-123")
    assert decode_access_token(token[:-2] + ("aa" if token[-2:] != "aa" else "bb")) is None

    expired = jwt.encode(
        {"sub": "user-123", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    assert decode_access_token(expired) is None

    wrong_key = jwt.encode({"sub": "user-123"}, "not-the-real-secret", algorithm=settings.JWT_ALGORITHM)
    assert decode_access_token(wrong_key) is None


# ---------- Roles ----------

def test_roles_normalize_and_legacy_developer_upgrades():
    assert normalize_role("developer") == ROLE_SUPER_ADMIN
    assert normalize_role("SUPER_ADMIN") == ROLE_SUPER_ADMIN
    assert normalize_role(None) == ROLE_USER
    assert normalize_role("hacker") == ROLE_USER
    assert is_super_admin({"role": "developer"})
    assert not is_super_admin({"role": "user"})
    assert not is_super_admin(None)


# ---------- OTP ----------

def test_otp_is_six_digits_and_hash_is_email_bound():
    otp = _generate_otp()
    assert len(otp) == settings.OTP_LENGTH and otp.isdigit()
    assert _hash_otp("a@x.com", "123456") == _hash_otp("A@X.com", "123456")  # case-insensitive email
    assert _hash_otp("a@x.com", "123456") != _hash_otp("b@x.com", "123456")
    assert _hash_otp("a@x.com", "123456") != _hash_otp("a@x.com", "123457")
