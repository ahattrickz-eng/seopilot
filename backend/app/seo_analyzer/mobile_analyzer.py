"""Module: mobile_analyzer.
Mobile SEO validation: missing viewport, invalid viewport configuration,
and measurable HTML mobile usability issues.
"""

import re


def analyze_mobile_seo(page):
    issues = []

    url = page.get("url", "")
    viewport = (page.get("viewport") or "").strip()
    fixed_width_elements = page.get("fixed_width_elements", 0)
    tiny_font_elements = page.get("tiny_font_elements", 0)
    has_deprecated_plugins = bool(page.get("has_deprecated_plugins"))

    # 1. Missing or invalid viewport
    if not viewport:
        issues.append({
            "title": "Missing viewport meta tag",
            "category": "Mobile SEO",
            "scope": "page",
            "severity": "High",
            "page_url": url,
            "current_value": 'No <meta name="viewport"> in <head>',
            "explanation": "Without a viewport meta tag, mobile browsers render desktop widths zoomed out, harming mobile-first indexing and usability.",
            "description": "Viewport meta tag is missing.",
            "suggested_fix": 'Add <meta name="viewport" content="width=device-width, initial-scale=1.0" /> inside <head>.',
        })
    else:
        vp_lower = viewport.lower()
        vp_problems = []
        if "width=device-width" not in vp_lower.replace(" ", ""):
            vp_problems.append("missing width=device-width")
        if "user-scalable=no" in vp_lower.replace(" ", "") or "user-scalable=0" in vp_lower.replace(" ", ""):
            vp_problems.append("disables pinch-to-zoom (user-scalable=no)")
        max_scale = re.search(r"maximum-scale\s*=\s*([0-9.]+)", vp_lower)
        if max_scale:
            try:
                if float(max_scale.group(1)) < 2.0:
                    vp_problems.append(f"restrictive maximum-scale={max_scale.group(1)}")
            except ValueError:
                pass

        if vp_problems:
            issues.append({
                "title": "Invalid viewport configuration",
                "category": "Mobile SEO",
                "scope": "page",
                "severity": "Medium",
                "page_url": url,
                "current_value": f'{viewport} ({", ".join(vp_problems)})',
                "explanation": "Improper viewport settings prevent responsive scaling or block accessibility zooming on mobile devices.",
                "description": f"Viewport configuration issue: {', '.join(vp_problems)}.",
                "suggested_fix": 'Use standard responsive markup: <meta name="viewport" content="width=device-width, initial-scale=1.0" />.',
            })

    # 2. Measurable mobile usability indicators
    usability_notes = []
    if fixed_width_elements > 0:
        usability_notes.append(f"{fixed_width_elements} fixed-width inline element(s) > 520px")
    if tiny_font_elements > 0:
        usability_notes.append(f"{tiny_font_elements} element(s) with inline font-size <= 10px")
    if has_deprecated_plugins:
        usability_notes.append("deprecated frame/embed/object plugin tags detected")

    if usability_notes:
        issues.append({
            "title": "Mobile usability issues detected",
            "category": "Mobile SEO",
            "scope": "page",
            "severity": "Low",
            "page_url": url,
            "current_value": "; ".join(usability_notes),
            "explanation": "Fixed pixel widths, tiny inline fonts, or legacy plugin tags can cause horizontal overflow and poor readability on smartphones.",
            "description": "; ".join(usability_notes),
            "suggested_fix": "Use responsive CSS widths (max-width: 100%), readable base font sizes (>= 14px–16px), and modern HTML5 elements.",
        })

    return issues
