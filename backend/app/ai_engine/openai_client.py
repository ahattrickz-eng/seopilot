
"""Gemini AI client configuration."""

from google import genai

from app.config.settings import settings


def get_gemini_client():

    if not settings.GEMINI_API_KEY:
        raise RuntimeError(
            "GEMINI_API_KEY is missing from .env"
        )

    return genai.Client(
        api_key=settings.GEMINI_API_KEY
    )
