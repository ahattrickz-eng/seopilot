
"""Prompt templates for AI-powered SEO recommendations."""

import json


def create_seo_prompt(website_url, issues):

    formatted_issues = json.dumps(
        issues,
        indent=2,
        default=str
    )

    return f"""
You are a senior technical SEO expert.

Analyse the actual SEO issues detected on this website.

WEBSITE URL:
{website_url}

DETECTED SEO ISSUES:
{formatted_issues}

YOUR TASK:

For every detected SEO issue, generate one specific,
useful and actionable recommendation.

Return these fields for every recommendation:

1. title:
   A short, specific title describing the problem.
   Avoid generic titles such as "SEO improvement".

2. issue_title:
   The original issue name from the detected SEO data.

3. importance:
   Explain why fixing this issue matters for SEO.

4. reason:
   Explain what is wrong in simple language.

5. recommendation:
   Describe the recommended solution.

6. implementation:
   Give clear, practical implementation steps.

7. example:
   Provide corrected HTML or content where applicable.
   If an example is not applicable, return an empty string.

8. priority:
   Choose High, Medium, or Low based on the supplied issue.

STRICT RULES:

- Return valid JSON only.
- Do not use Markdown or code fences.
- Do not invent website information.
- Only analyse the supplied SEO issues.
- Generate exactly one recommendation per supplied issue.
- Do not create duplicate recommendations.
- Use clear, beginner-friendly explanations.
- Make every title specific to its issue.
- Include practical implementation steps.
- Do not claim that changes have already been implemented.
- Do not recommend unrelated SEO improvements.
- Do not invent priority information beyond what the issue supports.

REQUIRED JSON FORMAT:

{{
    "recommendations": [
        {{
            "title": "Fix Missing Canonical URL",
            "issue_title": "Missing canonical tag",
            "importance": "High",
            "reason": "Explain the detected issue.",
            "recommendation": "Add an appropriate canonical URL.",
            "implementation": "Step 1: Identify the preferred URL. Step 2: Add the canonical tag inside the HTML head.",
            "example": "<link rel='canonical' href='{website_url}' />",
            "priority": "High"
        }}
    ]
}}

Remember:
The example above is only a format example.
Generate recommendations based exclusively on the actual detected issues.
"""
