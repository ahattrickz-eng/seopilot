"""Admin-editable runtime settings.

``settings.X`` everywhere in the app goes through ``RuntimeSettings``: if the
super admin saved a value for X in Admin -> Platform Settings it wins,
otherwise the value from .env / the defaults in ``settings.py`` is used.

Values live in MySQL (collection ``app_settings``, document ``_id="global"``).
Secret values (API keys, passwords) are encrypted with a key derived from
JWT_SECRET_KEY and are never returned to the browser, only a masked hint.
Changes apply without a restart (cache refresh every few seconds).
"""

from __future__ import annotations

import base64
import hashlib
import threading
import time
from datetime import datetime, timezone
from typing import Any

# --------------------------------------------------------------------------- #
# Registry of editable settings, grouped as they appear in the admin panel.
# type: str | int | float | bool | choice ; secret values are encrypted at rest.
# --------------------------------------------------------------------------- #
GROUPS: list[dict[str, Any]] = [
    {
        "id": "ai",
        "title": "AI providers",
        "description": "Keys and models used for AI recommendations and automated fixes.",
        "fields": [
            {"key": "AI_DEFAULT_PROVIDER", "label": "Default AI provider", "type": "choice",
             "choices": ["claude", "openai", "gemini", "ollama"],
             "help": "Tried first by Solve issues with AI and module fix plans. With gemini they use Claude, then OpenAI."},
            {"key": "ANTHROPIC_API_KEY", "label": "Claude (Anthropic) API key", "type": "str", "secret": True,
             "help": "From console.anthropic.com -> API keys."},
            {"key": "ANTHROPIC_MODEL", "label": "Claude model", "type": "str",
             "help": "For example claude-opus-5-5"},
            {"key": "OPENAI_API_KEY", "label": "OpenAI (ChatGPT) API key", "type": "str", "secret": True,
             "help": "From platform.openai.com -> API keys."},
            {"key": "OPENAI_MODEL", "label": "OpenAI model", "type": "str",
             "help": "For example gpt-4o-mini"},
            {"key": "GEMINI_API_KEY", "label": "Google Gemini API key (legacy)", "type": "str", "secret": True},
            {"key": "GEMINI_MODEL", "label": "Gemini model", "type": "str"},
            {"key": "OLLAMA_BASE_URL", "label": "Ollama URL (local AI)", "type": "str"},
            {"key": "OLLAMA_MODEL", "label": "Ollama model", "type": "str"},
        ],
    },
    {
        "id": "payments",
        "title": "Payments (Razorpay)",
        "description": "Use test keys first; switch the mode to live when you go to production.",
        "fields": [
            {"key": "RAZORPAY_MODE", "label": "Mode", "type": "choice", "choices": ["test", "live"]},
            {"key": "RAZORPAY_KEY_ID", "label": "Key ID", "type": "str",
             "help": "Starts with rzp_test_ or rzp_live_. Safe to show in the browser."},
            {"key": "RAZORPAY_KEY_SECRET", "label": "Key secret", "type": "str", "secret": True},
            {"key": "RAZORPAY_WEBHOOK_SECRET", "label": "Webhook secret", "type": "str", "secret": True},
            {"key": "CURRENCY", "label": "Currency", "type": "choice", "choices": ["INR", "USD"]},
            {"key": "PAYMENT_REMINDERS", "label": "Email customers before their paid plan ends", "type": "bool"},
        ],
    },
    {
        "id": "google",
        "title": "Google sign-in",
        "description": "Lets customers connect Google Analytics, Google Ads, Search Console and Tag Manager in Insights Studio.",
        "fields": [
            {"key": "GOOGLE_OAUTH_CLIENT_ID", "label": "Client ID", "type": "str",
             "help": "Google Cloud > APIs & Services > Credentials > Create OAuth client ID > Web application. "
                     "Authorized redirect URI: the address of this website followed by /insights/google"},
            {"key": "GOOGLE_OAUTH_CLIENT_SECRET", "label": "Client secret", "type": "str", "secret": True},
        ],
    },
    {
        "id": "company",
        "title": "Company & invoices",
        "description": "Printed on every GST invoice emailed to customers.",
        "fields": [
            {"key": "COMPANY_NAME", "label": "Legal company name", "type": "str"},
            {"key": "COMPANY_GSTIN", "label": "GSTIN", "type": "str", "help": "15 characters, e.g. 29ABCDE1234F1Z5."},
            {"key": "COMPANY_ADDRESS", "label": "Registered address", "type": "text"},
            {"key": "COMPANY_STATE", "label": "State (for CGST/SGST vs IGST)", "type": "str"},
            {"key": "COMPANY_EMAIL", "label": "Billing email", "type": "str"},
            {"key": "COMPANY_PHONE", "label": "Phone", "type": "str"},
            {"key": "INVOICE_PREFIX", "label": "Invoice number prefix", "type": "str"},
            {"key": "GST_RATE_PERCENT", "label": "GST rate (%)", "type": "float",
             "help": "Your prices already include GST. The invoice shows how much of the price is tax."},
            {"key": "INVOICE_SAC", "label": "Service code (SAC)", "type": "str",
             "help": "Printed on invoices. Ask your accountant if 997331 is right for you."},
            {"key": "COMPANY_LUT", "label": "LUT number", "type": "str",
             "help": "Only if you have one. Customers outside India then get an invoice without GST."},
        ],
    },
    {
        "id": "email",
        "title": "Email (SMTP)",
        "description": "Used for sign-up codes and invoice emails.",
        "fields": [
            {"key": "SMTP_HOST", "label": "SMTP host", "type": "str"},
            {"key": "SMTP_PORT", "label": "SMTP port", "type": "int"},
            {"key": "SMTP_USE_TLS", "label": "Use STARTTLS (port 587)", "type": "bool"},
            {"key": "SMTP_USERNAME", "label": "SMTP username", "type": "str"},
            {"key": "SMTP_PASSWORD", "label": "SMTP password", "type": "str", "secret": True},
            {"key": "SMTP_FROM_EMAIL", "label": "From email", "type": "str"},
            {"key": "SMTP_FROM_NAME", "label": "From name", "type": "str"},
            {"key": "EMAIL_VERIFICATION_REQUIRED", "label": "Require email code at sign-up", "type": "bool"},
        ],
    },
    {
        "id": "plans",
        "title": "Plans & pricing",
        "description": "Shown on the landing page and the Billing page. 0 = unlimited for limits.",
        "fields": [
            {"key": "PLAN_BASIC_MAX_WEBSITES", "label": "Basic: max websites", "type": "int"},
            {"key": "PLAN_BASIC_MAX_REPORTS", "label": "Basic: max reports", "type": "int"},
            {"key": "PLAN_BASIC_INITIAL_CREDITS", "label": "Basic: AI credits", "type": "int"},
            {"key": "PLAN_BASIC_MAX_CRAWL_PAGES", "label": "Basic: max pages per crawl", "type": "int"},
            {"key": "PLAN_PRO_PRICE_MONTHLY", "label": "Professional: price / month", "type": "int"},
            {"key": "PLAN_PRO_PRICE_ANNUAL", "label": "Professional: price / month (annual)", "type": "int"},
            {"key": "PLAN_PRO_INITIAL_CREDITS", "label": "Professional: AI credits", "type": "int"},
            {"key": "PLAN_PRO_MAX_WEBSITES", "label": "Professional: max websites", "type": "int"},
            {"key": "PLAN_PRO_MAX_REPORTS", "label": "Professional: max reports", "type": "int"},
            {"key": "PLAN_PRO_MAX_CRAWL_PAGES", "label": "Professional: max pages per crawl", "type": "int"},
            {"key": "PLAN_BUSINESS_PRICE_MONTHLY", "label": "Business: price / month", "type": "int"},
            {"key": "PLAN_BUSINESS_PRICE_ANNUAL", "label": "Business: price / month (annual)", "type": "int"},
            {"key": "PLAN_BUSINESS_INITIAL_CREDITS", "label": "Business: AI credits", "type": "int"},
            {"key": "PLAN_BUSINESS_MAX_WEBSITES", "label": "Business: max websites", "type": "int"},
            {"key": "PLAN_BUSINESS_MAX_REPORTS", "label": "Business: max reports", "type": "int"},
            {"key": "PLAN_BUSINESS_MAX_CRAWL_PAGES", "label": "Business: max pages per crawl", "type": "int"},
        ],
    },
    {
        "id": "credits",
        "title": "AI credit costs",
        "description": "Credits deducted per AI action.",
        "fields": [
            {"key": "CREDIT_COST_AI_RECOMMENDATIONS", "label": "AI recommendations", "type": "int"},
            {"key": "CREDIT_COST_AI_SOLVE", "label": "Solve with AI", "type": "int"},
            {"key": "CREDIT_COST_AI_ASK", "label": "Ask AI", "type": "int"},
            {"key": "CREDIT_COST_AI_FIX_CODE", "label": "AI code fix", "type": "int"},
            {"key": "CREDIT_COST_AI_ANALYZE_CODE", "label": "AI code analysis", "type": "int"},
            {"key": "CREDIT_COST_WP_AI_RECOMMENDATIONS", "label": "WordPress: AI recommendations", "type": "int"},
            {"key": "CREDIT_COST_WP_AI_OPTIMIZATION", "label": "WordPress: AI optimization", "type": "int"},
            {"key": "CREDIT_COST_WP_AI_CONTENT", "label": "WordPress: AI content", "type": "int"},
        ],
    },
]

FIELDS: dict[str, dict[str, Any]] = {f["key"]: f for g in GROUPS for f in g["fields"]}
SECRET_KEYS = {k for k, f in FIELDS.items() if f.get("secret")}

_COLLECTION = "app_settings"
_DOC_ID = "global"
_TTL_SECONDS = 5.0
_ENC_PREFIX = "enc:v1:"


# --------------------------------------------------------------------------- #
# Encryption for secrets at rest
# --------------------------------------------------------------------------- #
def _fernet(jwt_secret: str):
    from cryptography.fernet import Fernet

    key = base64.urlsafe_b64encode(hashlib.sha256(("seopilot-settings:" + jwt_secret).encode()).digest())
    return Fernet(key)


def mask_secret(value: str) -> str:
    value = value or ""
    if not value:
        return ""
    return ("•" * 8) + value[-4:] if len(value) > 8 else "•" * len(value)


def coerce(key: str, value: Any) -> Any:
    """Validate and convert an incoming admin value to the field's type."""
    field = FIELDS[key]
    t = field["type"]
    if t == "bool":
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)
    if t == "int":
        v = int(float(value))
        if v < 0:
            raise ValueError(f"{field['label']} cannot be negative")
        return v
    if t == "float":
        v = float(value)
        if v < 0:
            raise ValueError(f"{field['label']} cannot be negative")
        return v
    v = "" if value is None else str(value).strip()
    if t == "choice" and v not in field["choices"]:
        raise ValueError(f"{field['label']} must be one of: {', '.join(field['choices'])}")
    if len(v) > 4000:
        raise ValueError(f"{field['label']} is too long")
    return v


class RuntimeSettings:
    """Proxy over the pydantic Settings object with DB overrides."""

    def __init__(self, base):
        object.__setattr__(self, "_base", base)
        object.__setattr__(self, "_cache", {})
        object.__setattr__(self, "_loaded_at", 0.0)
        object.__setattr__(self, "_lock", threading.Lock())
        object.__setattr__(self, "_loading", False)

    # ---- storage ----
    def _db_doc(self) -> dict:
        from app.database.connection import get_database

        return get_database()[_COLLECTION].find_one({"_id": _DOC_ID}) or {}

    def _decrypt(self, raw: Any) -> Any:
        if isinstance(raw, str) and raw.startswith(_ENC_PREFIX):
            try:
                return _fernet(self._base.JWT_SECRET_KEY).decrypt(raw[len(_ENC_PREFIX):].encode()).decode()
            except Exception:
                return None  # JWT secret changed: treat as not set (falls back to .env)
        return raw

    def _overrides(self) -> dict:
        now = time.monotonic()
        if now - self._loaded_at < _TTL_SECONDS or self._loading:
            return self._cache
        with self._lock:
            if now - self._loaded_at < _TTL_SECONDS:
                return self._cache
            object.__setattr__(self, "_loading", True)
            try:
                values = (self._db_doc().get("values") or {})
                cache = {}
                for k, raw in values.items():
                    if k in FIELDS:
                        v = self._decrypt(raw)
                        if v is not None:
                            cache[k] = v
                object.__setattr__(self, "_cache", cache)
            except Exception:
                pass  # DB not reachable yet: keep last known values / .env
            finally:
                object.__setattr__(self, "_loaded_at", time.monotonic())
                object.__setattr__(self, "_loading", False)
        return self._cache

    def invalidate(self) -> None:
        object.__setattr__(self, "_loaded_at", 0.0)

    # ---- attribute access ----
    def __getattr__(self, name: str) -> Any:
        if name in FIELDS:
            overrides = self._overrides()
            if name in overrides:
                return overrides[name]
        return getattr(self._base, name)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(self._base, name, value)

    # ---- admin API helpers ----
    def describe(self) -> dict:
        """All groups with current values (secrets masked) and where each comes from."""
        self.invalidate()
        overrides = self._overrides()
        doc = {}
        try:
            doc = self._db_doc()
        except Exception:
            pass
        groups = []
        for g in GROUPS:
            fields = []
            for f in g["fields"]:
                key = f["key"]
                env_value = getattr(self._base, key, "")
                in_db = key in overrides
                value = overrides[key] if in_db else env_value
                item = {k: v for k, v in f.items()}
                item["source"] = "admin" if in_db else ("env" if value not in ("", None) else "unset")
                if f.get("secret"):
                    item["is_set"] = bool(value)
                    item["hint"] = mask_secret(str(value or ""))
                    item["value"] = ""
                else:
                    item["value"] = value
                fields.append(item)
            groups.append({**{k: v for k, v in g.items() if k != "fields"}, "fields": fields})
        return {
            "groups": groups,
            "updated_at": doc.get("updated_at"),
            "updated_by": doc.get("updated_by"),
        }

    def save(self, changes: dict[str, Any], clear: list[str], admin_email: str) -> list[str]:
        """Apply admin changes. Empty secret = keep current. Keys in ``clear`` revert to .env."""
        from app.database.connection import get_database

        unknown = [k for k in list(changes) + list(clear) if k not in FIELDS]
        if unknown:
            raise ValueError(f"Unknown setting(s): {', '.join(unknown)}")
        sets: dict[str, Any] = {}
        changed: list[str] = []
        fernet = _fernet(self._base.JWT_SECRET_KEY)
        for key, raw in changes.items():
            if key in SECRET_KEYS:
                if raw in (None, ""):
                    continue
                value = coerce(key, raw)
                sets[f"values.{key}"] = _ENC_PREFIX + fernet.encrypt(value.encode()).decode()
            else:
                sets[f"values.{key}"] = coerce(key, raw)
            changed.append(key)
        update: dict[str, Any] = {
            "$set": {**sets, "updated_at": datetime.now(timezone.utc), "updated_by": admin_email},
        }
        if clear:
            update["$unset"] = {f"values.{k}": "" for k in clear}
            changed.extend(k for k in clear if k not in changed)
        get_database()[_COLLECTION].update_one({"_id": _DOC_ID}, update, upsert=True)
        self.invalidate()
        return changed
