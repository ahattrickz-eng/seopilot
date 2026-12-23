"""Module: seo_schema. Add implementation here."""

from pydantic import BaseModel
from typing import Any


class SEOIssue(BaseModel):

    title: str

    category: str

    severity: str

    page_url: str

    current_value: Any = None

    suggested_fix: str = ""

    description: str = ""


class SEOReport(BaseModel):

    score: int

    grade: str

    pages_scanned: int

    issues: list[SEOIssue] = []

    keywords: list[dict] = []

    summary: dict = {}
