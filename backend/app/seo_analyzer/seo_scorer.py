"""Module: seo_scorer.
Multi-category SEO scoring across all 7 SEO pillars:
On-Page, Technical, Image, Link, Advanced, Mobile, and Performance SEO.
Treats optional Info advisories as non-penalizing recommendations.
"""

SEVERITY_DEDUCTIONS = {
    "Critical": 18,
    "High": 11,
    "Medium": 5,
    "Low": 2,
    "Info": 0,
}


def _score_issue_list(issues: list[dict]) -> int:
    score = 100

    for issue in issues:
        severity = issue.get("severity", "Low")
        base = SEVERITY_DEDUCTIONS.get(severity, 2)
        if base == 0:
            continue

        affected_count = issue.get("affected_count") or len(
            issue.get("affected_pages") or []
        ) or 1

        spread_penalty = 0
        if severity == "Critical" and affected_count > 1:
            spread_penalty = min(8, (affected_count - 1) * 2)
        elif severity == "High" and affected_count > 1:
            spread_penalty = min(6, (affected_count - 1) * 2)
        elif severity == "Medium" and affected_count > 2:
            spread_penalty = min(3, affected_count - 2)
        elif severity == "Low" and affected_count > 4:
            spread_penalty = 1

        score -= base + spread_penalty

    return max(0, min(100, round(score)))


def calculate_category_scores(issues: list[dict]) -> dict:
    """Calculate all 7 category scores plus weighted Overall SEO score."""
    on_page = _score_issue_list([
        i for i in issues if i.get("category") in ("On-Page SEO", "Content SEO")
    ])
    technical = _score_issue_list([
        i for i in issues if i.get("category") == "Technical SEO"
    ])
    image = _score_issue_list([
        i for i in issues if i.get("category") == "Image SEO"
    ])
    link = _score_issue_list([
        i for i in issues if i.get("category") == "Link SEO"
    ])
    advanced = _score_issue_list([
        i for i in issues if i.get("category") == "Advanced SEO"
    ])
    mobile = _score_issue_list([
        i for i in issues if i.get("category") == "Mobile SEO"
    ])
    performance = _score_issue_list([
        i for i in issues if i.get("category") == "Performance SEO"
    ])

    # Weighted overall score across all 7 pillars
    overall = round(
        on_page * 0.24
        + technical * 0.24
        + performance * 0.14
        + mobile * 0.12
        + link * 0.10
        + image * 0.08
        + advanced * 0.08
    )

    return {
        "overall": max(0, min(100, overall)),
        "on_page": on_page,
        "technical": technical,
        "image": image,
        "link": link,
        "advanced": advanced,
        "mobile": mobile,
        "performance": performance,
        # Backwards-compatible alias
        "content": on_page,
    }


def calculate_seo_score(issues: list[dict]) -> int:
    return calculate_category_scores(issues)["overall"]


def calculate_page_score(page_issues: list[dict]) -> int:
    score = 100
    for issue in page_issues:
        score -= SEVERITY_DEDUCTIONS.get(issue.get("severity", "Low"), 2)
    return max(0, min(100, score))


def get_seo_grade(score: int) -> str:
    if score >= 90:
        return "Excellent"
    elif score >= 75:
        return "Good"
    elif score >= 60:
        return "Average"
    elif score >= 40:
        return "Poor"
    else:
        return "Critical"
