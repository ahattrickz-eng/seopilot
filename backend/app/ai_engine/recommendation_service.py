
"""Generate SEO recommendations using Google Gemini."""

import json

from app.ai_engine.openai_client import get_gemini_client
from app.ai_engine.prompt_templates import create_seo_prompt
from app.config.settings import settings


def generate_recommendations(website_url, issues):

    if not issues:
        return {
            "recommendations": [],
            "message": "No SEO issues found."
        }

    client = get_gemini_client()

    prompt = create_seo_prompt(
        website_url,
        issues
    )

    try:
        response = client.models.generate_content(
            model=settings.GEMINI_MODEL,
            contents=(
                "You are an expert SEO analyst. "
                "Analyse the website issues and return valid JSON only. "
                "Do not use Markdown code blocks.\n\n"
                + prompt
            ),
            config={
                "response_mime_type": "application/json"
            }
        )

        result = response.text

        if not result:
            raise ValueError("Gemini returned an empty response.")

        return json.loads(result)

    except json.JSONDecodeError:
        return {
            "recommendations": [],
            "error": "AI returned an invalid JSON response."
        }

    except Exception as error:
        raise RuntimeError(
            f"Could not generate AI recommendations: {str(error)}"
        ) from error
