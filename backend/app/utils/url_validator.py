"""Module: url_validator. Add implementation here."""

from urllib.parse import urlparse


def validate_url(url: str) -> bool:

    try:
        parsed = urlparse(url)

        if parsed.scheme not in ["http", "https"]:
            return False

        if not parsed.hostname:
            return False

        return True

    except Exception:
        return False
