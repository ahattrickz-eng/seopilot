"""Encryption for the keys and tokens that customers give us."""

from typing import Any

from app.analytics.types import AnalyticsError
from app.config.runtime_settings import _fernet
from app.config.settings import settings

MARK = "enc:v1:"


def encrypt(value: str) -> str:
    return MARK + _fernet(settings.JWT_SECRET_KEY).encrypt(value.encode()).decode() if value else ""


def decrypt(value: Any) -> Any:
    if isinstance(value, str) and value.startswith(MARK):
        try:
            return _fernet(settings.JWT_SECRET_KEY).decrypt(value[len(MARK):].encode()).decode()
        except Exception:
            raise AnalyticsError("The saved key can no longer be read. Enter it again")
    return value
