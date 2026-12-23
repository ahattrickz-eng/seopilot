"""WordPress Premium AI Services powered by existing Google Gemini integration.

Reuses `app.ai_engine.openai_client.get_gemini_client` and `app.ai_engine.recommendation_service`.
Never exposes backend credentials. Raises errors cleanly on failure so `credit_service`
refunds reserved credits automatically.
"""

import json
import re
from typing import Any

from app.ai_engine.openai_client import get_gemini_client
from app.ai_engine.recommendation_service import generate_recommendations
from app.config.settings import settings


def _parse_json_response(raw_text: str) -> dict[str, Any]:
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.I)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
        return {"items": data}
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.S)
        if match:
            return json.loads(match.group(0))
        raise ValueError("AI returned an invalid JSON response.")


def run_wp_ai_recommendations(website_url: str, issues: list[dict]) -> dict[str, Any]:
    """Reuse existing Gemini recommendation_service for WordPress sites."""
    if not issues:
        return {
            "recommendations": [],
            "source": "gemini",
        }

    ai_result = generate_recommendations(website_url, issues)
    if isinstance(ai_result, dict):
        if ai_result.get("error"):
            raise RuntimeError(ai_result["error"])
        recommendations = ai_result.get("recommendations", [])
    elif isinstance(ai_result, list):
        recommendations = ai_result
    else:
        raise RuntimeError("Unexpected AI response format.")

    if not isinstance(recommendations, list):
        raise RuntimeError("Recommendations must be a list.")

    return {
        "recommendations": recommendations,
        "source": "gemini",
    }


def run_wp_ai_optimization(
    *,
    site_url: str,
    page_url: str = "",
    current_title: str = "",
    current_meta_description: str = "",
    content_excerpt: str = "",
    focus_keyword: str = "",
    issues: list[dict] | None = None,
    plan_tier: str = "professional",
) -> dict[str, Any]:
    """Generate WordPress SEO optimization package (meta tags, headings, schema, technical fixes) via Gemini."""
    client = get_gemini_client()
    target = page_url or site_url
    issues_summary = json.dumps((issues or [])[:15], default=str)
    depth_note = (
        "Provide Business-tier enterprise depth including advanced JSON-LD schema, "
        "Core Web Vitals recommendations, and internal linking architecture."
        if plan_tier == "business"
        else "Provide clear, actionable WordPress-ready SEO optimizations."
    )

    prompt = f"""
You are SEOPilot's expert WordPress SEO optimizer. {depth_note}

SITE URL: {site_url}
PAGE URL: {target}
CURRENT TITLE: {current_title or "(missing)"}
CURRENT META DESCRIPTION: {current_meta_description or "(missing)"}
FOCUS KEYWORD: {focus_keyword or "(auto-detect from context)"}
PAGE CONTENT EXCERPT:
{(content_excerpt or "")[:2000]}

DETECTED SEO ISSUES:
{issues_summary}

Return ONLY valid JSON matching this exact schema (no Markdown fences):
{{
  "optimized_title": "Compelling 45-60 character SEO title",
  "optimized_meta_description": "Compelling 130-155 character meta description",
  "recommended_h1": "Primary H1 heading",
  "recommended_slug": "seo-friendly-url-slug",
  "schema_json_ld": "<script type=\\"application/ld+json\\">...</script>",
  "wordpress_fixes": [
    {{
      "issue": "Issue name",
      "priority": "High | Medium | Low",
      "action": "Exact WordPress step or snippet to fix it"
    }}
  ],
  "estimated_impact": "Brief 1-2 sentence summary of expected SEO gains."
}}
"""

    response = client.models.generate_content(
        model=settings.GEMINI_MODEL,
        contents=prompt,
        config={"response_mime_type": "application/json"},
    )
    if not response.text:
        raise RuntimeError("Gemini returned an empty optimization response.")

    parsed = _parse_json_response(response.text)
    return {
        "optimization": parsed,
        "source": "gemini",
        "plan_tier": plan_tier,
    }


def run_wp_ai_content_suggestions(
    *,
    site_url: str,
    topic: str = "",
    current_content: str = "",
    target_audience: str = "",
    plan_tier: str = "professional",
) -> dict[str, Any]:
    """Generate AI Content & Keyword Suggestions for WordPress posts/pages via Gemini."""
    client = get_gemini_client()

    prompt = f"""
You are SEOPilot's WordPress SEO content strategist ({plan_tier} tier).

SITE URL: {site_url}
TOPIC / PAGE TITLE: {topic or "(general site homepage)"}
TARGET AUDIENCE: {target_audience or "General organic search visitors"}
EXISTING CONTENT EXCERPT:
{(current_content or "")[:2000]}

Return ONLY valid JSON matching this exact schema (no Markdown fences):
{{
  "primary_keywords": ["keyword 1", "keyword 2", "keyword 3"],
  "long_tail_keywords": ["long tail 1", "long tail 2", "long tail 3", "long tail 4"],
  "suggested_headings": ["H2 heading 1", "H2 heading 2", "H2 heading 3", "H2 heading 4"],
  "content_improvements": [
    {{
      "title": "Improvement area",
      "suggestion": "Concrete editorial recommendation to boost rankings and engagement."
    }}
  ],
  "faq_ideas": [
    {{
      "question": "Search-intent FAQ question",
      "answer_outline": "Concise answer outline suitable for FAQ schema."
    }}
  ],
  "internal_linking_tips": ["Tip 1", "Tip 2"]
}}
"""

    response = client.models.generate_content(
        model=settings.GEMINI_MODEL,
        contents=prompt,
        config={"response_mime_type": "application/json"},
    )
    if not response.text:
        raise RuntimeError("Gemini returned an empty content suggestions response.")

    parsed = _parse_json_response(response.text)
    return {
        "suggestions": parsed,
        "source": "gemini",
        "plan_tier": plan_tier,
    }
