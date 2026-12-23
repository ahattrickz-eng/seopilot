"""Admin -> Platform Settings: AI keys, Razorpay, company/GST, SMTP, plans, credit costs.

Saved values override .env immediately (no restart). Secrets are encrypted at
rest and never sent back to the browser.
"""

from __future__ import annotations

import smtplib
import ssl
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.authentication.dependencies import require_super_admin
from app.config.runtime_settings import FIELDS
from app.config.settings import settings
from app.services.activity_log_service import log_system_event

router = APIRouter(
    prefix="/admin/settings",
    tags=["Super Admin: Platform Settings"],
    dependencies=[Depends(require_super_admin)],
)


class SaveSettingsRequest(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    clear: list[str] = Field(default_factory=list)


class TestRequest(BaseModel):
    # Optional unsaved values typed in the form; saved settings are used otherwise.
    values: dict[str, Any] = Field(default_factory=dict)


@router.get("")
def get_settings():
    return settings.describe()


@router.put("")
def save_settings(data: SaveSettingsRequest, current_admin: dict = Depends(require_super_admin)):
    try:
        changed = settings.save(data.values, data.clear, current_admin.get("email", ""))
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if changed:
        log_system_event(
            "settings_updated",
            f"Platform settings updated: {', '.join(changed)}",
            user_id=current_admin.get("id"),
            user_email=current_admin.get("email"),
            metadata={"keys": changed},  # key names only, never values
        )
    return {"message": "Settings saved" if changed else "No changes", "changed": changed, **settings.describe()}


def _pick(values: dict[str, Any], key: str) -> Any:
    v = values.get(key)
    if v not in (None, ""):
        return v
    return getattr(settings, key)


def _test_anthropic(v: dict) -> str:
    import anthropic

    key = _pick(v, "ANTHROPIC_API_KEY")
    if not key:
        raise ValueError("Claude API key is not set")
    client = anthropic.Anthropic(api_key=key, timeout=20, max_retries=0)
    model = _pick(v, "ANTHROPIC_MODEL")
    try:
        info = client.models.retrieve(model)
        return f"Connected. Model {info.id} is available."
    except anthropic.NotFoundError:
        client.models.list(limit=1)
        return f"Key works, but model '{model}' was not found for this account."
    except anthropic.AuthenticationError:
        raise ValueError("Claude rejected the API key")


def _test_openai(v: dict) -> str:
    import openai

    key = _pick(v, "OPENAI_API_KEY")
    if not key:
        raise ValueError("OpenAI API key is not set")
    kwargs = {"api_key": key, "timeout": 20, "max_retries": 0}
    if settings.OPENAI_BASE_URL:
        kwargs["base_url"] = settings.OPENAI_BASE_URL
    client = openai.OpenAI(**kwargs)
    model = _pick(v, "OPENAI_MODEL")
    try:
        client.models.retrieve(model)
        return f"Connected. Model {model} is available."
    except openai.NotFoundError:
        return f"Key works, but model '{model}' was not found for this account."
    except openai.AuthenticationError:
        raise ValueError("OpenAI rejected the API key")


def _test_razorpay(v: dict) -> str:
    key_id, secret = _pick(v, "RAZORPAY_KEY_ID"), _pick(v, "RAZORPAY_KEY_SECRET")
    if not key_id or not secret:
        raise ValueError("Razorpay key ID and key secret are both required")
    r = httpx.get("https://api.razorpay.com/v1/orders", params={"count": 1}, auth=(key_id, secret), timeout=20)
    if r.status_code == 401:
        raise ValueError("Razorpay rejected the key ID / secret")
    r.raise_for_status()
    mode = "live" if str(key_id).startswith("rzp_live_") else "test"
    return f"Connected to Razorpay ({mode} keys)."


def _test_smtp(v: dict) -> str:
    host, port = _pick(v, "SMTP_HOST"), int(_pick(v, "SMTP_PORT") or 587)
    user, password = _pick(v, "SMTP_USERNAME"), _pick(v, "SMTP_PASSWORD")
    use_tls = v.get("SMTP_USE_TLS", settings.SMTP_USE_TLS)
    if not host:
        raise ValueError("SMTP host is not set")
    ctx = ssl.create_default_context()
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, context=ctx, timeout=20)
    else:
        server = smtplib.SMTP(host, port, timeout=20)
        if use_tls:
            server.starttls(context=ctx)
    try:
        if user:
            server.login(user, password)
    except smtplib.SMTPAuthenticationError:
        raise ValueError("SMTP server rejected the username / password")
    finally:
        try:
            server.quit()
        except Exception:
            pass
    return f"Signed in to {host}:{port}. No email was sent."


_TESTS = {
    "anthropic": _test_anthropic,
    "openai": _test_openai,
    "razorpay": _test_razorpay,
    "smtp": _test_smtp,
}


@router.post("/test/{target}")
def test_connection(target: str, data: TestRequest):
    fn = _TESTS.get(target)
    if not fn:
        raise HTTPException(status_code=404, detail=f"Unknown test '{target}'")
    values = {k: v for k, v in data.values.items() if k in FIELDS}
    try:
        return {"ok": True, "message": fn(values)}
    except ValueError as exc:
        return {"ok": False, "message": str(exc)}
    except Exception as exc:  # network errors, timeouts, unexpected API errors
        return {"ok": False, "message": f"Connection failed: {type(exc).__name__}: {str(exc)[:200]}"}
