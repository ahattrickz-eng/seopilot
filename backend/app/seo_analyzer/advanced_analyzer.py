"""Module: advanced_analyzer.
Complete Advanced SEO checks: Open Graph (title, description, image, url, type),
Twitter Card metadata, JSON-LD / Microdata / RDFa detection, Schema.org validation,
hreflang validation, and pagination link analysis.
"""

import re
from urllib.parse import parse_qs, urlparse

HREFLANG_PATTERN = re.compile(r"^(x-default|[a-z]{2,3}(-[a-z]{4})?(-([a-z]{2}|\d{3}))?)$", re.I)


def _looks_paginated_url(url: str) -> bool:
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    if any(k.lower() in ("page", "p", "paged") for k in qs):
        return True
    return bool(re.search(r"/page/\d+/?$", parsed.path or "", flags=re.I))


SCHEMA_REQUIRED_FIELDS = {
    "organization": ("name",),
    "localbusiness": ("name",),
    "website": ("name", "url"),
    "article": ("headline",),
    "blogposting": ("headline",),
    "newsarticle": ("headline",),
    "product": ("name",),
    "breadcrumblist": ("itemListElement",),
}


def _validate_schema_objects(json_ld_items: list) -> list[str]:
    problems = []

    def _check_node(obj, inherited_ctx: str = ""):
        if not isinstance(obj, dict):
            problems.append("JSON-LD entry is not an object")
            return
        ctx = str(obj.get("@context") or inherited_ctx or "").lower()
        if not inherited_ctx and "schema.org" not in ctx:
            problems.append("Missing or non-Schema.org @context")
        if isinstance(obj.get("@graph"), list):
            for child in obj["@graph"]:
                _check_node(child, inherited_ctx=ctx or "https://schema.org")
            return
        raw_type = obj.get("@type")
        if not raw_type:
            problems.append("Missing @type property in Schema.org JSON-LD")
            return
        types = raw_type if isinstance(raw_type, list) else [raw_type]
        for t in types:
            t_key = str(t).strip().lower()
            req = SCHEMA_REQUIRED_FIELDS.get(t_key, ())
            missing = [f for f in req if not obj.get(f)]
            if missing:
                problems.append(f'Schema "{t}" missing recommended field(s): {", ".join(missing)}')

    for item in json_ld_items:
        objects = item if isinstance(item, list) else [item]
        for obj in objects:
            _check_node(obj)
    return list(dict.fromkeys(problems))


def analyze_advanced_seo(page, site_has_multilingual: bool = False):
    issues = []

    url = page.get("url", "")
    og = page.get("open_graph") or {}
    twitter = page.get("twitter_card") or {}
    json_ld_items = page.get("json_ld_items") or []
    json_ld_count = page.get("json_ld_count", len(json_ld_items))
    json_ld_invalid = page.get("json_ld_invalid") or []
    microdata_types = page.get("microdata_types") or []
    rdfa_types = page.get("rdfa_types") or []
    hreflangs = page.get("hreflangs") or []
    pagination = page.get("pagination") or {}
    canonical = (page.get("canonical") or "").strip()

    # 1. Open Graph recommendations (title, description, image, url, type)
    og_checks = [
        ("title", "Missing Open Graph title", "Low", "og:title"),
        ("description", "Missing Open Graph description", "Low", "og:description"),
        ("image", "Missing Open Graph image", "Low", "og:image"),
        ("url", "Missing Open Graph URL", "Info", "og:url"),
        ("type", "Missing Open Graph type", "Info", "og:type"),
    ]
    for field, title_label, sev, prop_name in og_checks:
        if not og.get(field):
            issues.append({
                "title": title_label,
                "category": "Advanced SEO",
                "scope": "page",
                "severity": sev,
                "page_url": url,
                "current_value": f'No <meta property="{prop_name}">',
                "explanation": f"Adding {prop_name} improves how this page renders when shared on social platforms and messaging apps.",
                "description": f"Optional social tag {prop_name} is missing.",
                "suggested_fix": f'Add <meta property="{prop_name}" content="..." /> inside <head>.',
            })

    # Validate og:image absolute URL format when present
    if og.get("image"):
        parsed_og_img = urlparse(og["image"])
        if parsed_og_img.scheme not in ("http", "https") or not parsed_og_img.netloc:
            issues.append({
                "title": "Invalid Open Graph image URL",
                "category": "Advanced SEO",
                "scope": "page",
                "severity": "Low",
                "page_url": url,
                "current_value": og["image"],
                "explanation": "Open Graph image URLs should be absolute https:// URLs so social crawlers can fetch the preview image reliably.",
                "description": "og:image is not a valid absolute HTTP/HTTPS URL.",
                "suggested_fix": 'Use a full absolute HTTPS URL in <meta property="og:image" content="https://..." />.',
            })

    # 2. Twitter Card metadata (card + title/description/image completeness)
    if not twitter.get("card"):
        issues.append({
            "title": "Missing Twitter Card metadata",
            "category": "Advanced SEO",
            "scope": "page",
            "severity": "Info",
            "page_url": url,
            "current_value": 'No <meta name="twitter:card">',
            "explanation": "Twitter/X Card tags control rich link previews when pages are shared on X.",
            "description": "Optional Twitter Card metadata (twitter:card) is missing.",
            "suggested_fix": 'Add <meta name="twitter:card" content="summary_large_image" /> along with twitter:title, twitter:description, and twitter:image.',
        })
    else:
        missing_tw = [
            f"twitter:{k}"
            for k in ("title", "description", "image")
            if not twitter.get(k) and not og.get(k)
        ]
        if missing_tw:
            issues.append({
                "title": "Incomplete Twitter Card metadata",
                "category": "Advanced SEO",
                "scope": "page",
                "severity": "Info",
                "page_url": url,
                "current_value": f"Missing: {', '.join(missing_tw)}",
                "explanation": "Twitter/X Cards work best when title, description, and image are supplied (or mirrored via Open Graph).",
                "description": f"Missing Twitter Card tags: {', '.join(missing_tw)}.",
                "suggested_fix": f"Add {', '.join(missing_tw)} meta tags inside <head>.",
            })

    # 3. Structured Data detection (JSON-LD, Microdata, RDFa) & Schema.org validation
    has_any_structured_data = bool(json_ld_count > 0 or microdata_types or rdfa_types)

    if json_ld_invalid:
        issues.append({
            "title": "Invalid or malformed JSON-LD structured data",
            "category": "Advanced SEO",
            "scope": "page",
            "severity": "High",
            "page_url": url,
            "current_value": "; ".join(json_ld_invalid[:3]),
            "explanation": "Malformed JSON-LD prevents search engines from parsing structured data and disqualifies rich snippets.",
            "description": "Invalid JSON-LD syntax detected.",
            "suggested_fix": "Fix JSON syntax errors in <script type=\"application/ld+json\"> blocks and test with Google Rich Results Test.",
        })
    elif json_ld_items:
        schema_problems = _validate_schema_objects(json_ld_items)
        if schema_problems:
            issues.append({
                "title": "Schema.org validation warning",
                "category": "Advanced SEO",
                "scope": "page",
                "severity": "Medium",
                "page_url": url,
                "current_value": "; ".join(schema_problems[:3]),
                "explanation": "JSON-LD blocks should specify @context: https://schema.org and a valid @type so search engines recognize the entity.",
                "description": "; ".join(schema_problems[:3]),
                "suggested_fix": 'Include "@context": "https://schema.org" and an appropriate "@type" in every JSON-LD object.',
            })

    if not has_any_structured_data and not json_ld_invalid:
        issues.append({
            "title": "Missing structured data (JSON-LD / Microdata / RDFa)",
            "category": "Advanced SEO",
            "scope": "page",
            "severity": "Info",
            "page_url": url,
            "current_value": "0 JSON-LD, 0 Microdata, 0 RDFa blocks detected",
            "explanation": "Adding Schema.org structured data (recommended: JSON-LD) helps search engines understand entities for rich search enhancements.",
            "description": "No JSON-LD, Microdata, or RDFa structured data detected.",
            "suggested_fix": "Add relevant Schema.org JSON-LD markup (Organization, WebSite, Product, or Article) inside <head>.",
        })

    # 4. Hreflang validation (invalid codes, duplicate codes, OR missing on multilingual sites)
    invalid_hreflangs = []
    seen_hl_codes: dict[str, int] = {}
    for hl in hreflangs:
        code = (hl.get("hreflang") or "").strip()
        href = (hl.get("href") or "").strip()
        if code:
            seen_hl_codes[code.lower()] = seen_hl_codes.get(code.lower(), 0) + 1
        parsed_h = urlparse(href)
        if not HREFLANG_PATTERN.match(code) or parsed_h.scheme not in ("http", "https") or not parsed_h.netloc:
            invalid_hreflangs.append(f'{code or "(empty)"} -> {href}')

    dup_hl_codes = [c for c, cnt in seen_hl_codes.items() if cnt > 1]
    if dup_hl_codes:
        issues.append({
            "title": "Duplicate hreflang language codes",
            "category": "Advanced SEO",
            "scope": "page",
            "severity": "Medium",
            "page_url": url,
            "current_value": f"Duplicate hreflang code(s): {', '.join(dup_hl_codes[:5])}",
            "explanation": "Declaring the same hreflang code multiple times on a single page creates conflicting international targeting signals.",
            "description": f"Duplicate hreflang codes found: {', '.join(dup_hl_codes)}.",
            "suggested_fix": "Ensure each hreflang language/region code appears only once per page.",
        })

    if invalid_hreflangs:
        issues.append({
            "title": "Invalid hreflang attribute",
            "category": "Advanced SEO",
            "scope": "page",
            "severity": "Medium",
            "page_url": url,
            "current_value": "; ".join(invalid_hreflangs[:3]),
            "explanation": "Invalid ISO language/region codes or malformed hreflang URLs cause search engines to ignore international targeting tags.",
            "description": f"{len(invalid_hreflangs)} invalid hreflang tag(s) detected.",
            "suggested_fix": "Use valid ISO 639-1 language codes (e.g., en, en-US, fr-CA, x-default) with absolute URLs.",
        })
    else:
        parsed = urlparse(url)
        url_has_locale = bool(re.match(r"^/(en|es|fr|de|hi|ar|pt|ja|zh|it|ru)(/|$)", parsed.path or "", flags=re.I))
        if (site_has_multilingual or url_has_locale) and not hreflangs:
            issues.append({
                "title": "Missing hreflang attributes",
                "category": "Advanced SEO",
                "scope": "page",
                "severity": "Info",
                "page_url": url,
                "current_value": f'html lang="{page.get("html_lang") or "unset"}", 0 hreflang tags',
                "explanation": "Multilingual or regional pages benefit from reciprocal hreflang tags so search engines serve the right locale.",
                "description": "No hreflang alternate links detected on localized page.",
                "suggested_fix": "Add reciprocal <link rel=\"alternate\" hreflang=\"...\" /> tags plus x-default.",
            })

    # 5. Pagination analysis
    if _looks_paginated_url(url):
        has_rel_nav = bool(pagination.get("next") or pagination.get("prev"))
        if not has_rel_nav:
            issues.append({
                "title": "Pagination link tags missing",
                "category": "Advanced SEO",
                "scope": "page",
                "severity": "Info",
                "page_url": url,
                "current_value": "Paginated URL without rel=\"next\"/rel=\"prev\"",
                "explanation": "Paginated archive URLs benefit from clear pagination navigation and self-referencing canonicals.",
                "description": "Paginated page has no rel=\"next\" or rel=\"prev\" tags.",
                "suggested_fix": "Use self-referencing canonicals and crawlable next/previous links on paginated archives.",
            })
        elif canonical and canonical.rstrip("/") != url.rstrip("/"):
            issues.append({
                "title": "Paginated page canonical points away from self",
                "category": "Advanced SEO",
                "scope": "page",
                "severity": "Medium",
                "page_url": url,
                "current_value": f"Canonical: {canonical}",
                "explanation": "Pointing page 2+ canonicals to page 1 can cause search engines to drop deeper paginated pages from indexing.",
                "description": "Paginated URL canonical points to a different page.",
                "suggested_fix": "Set each paginated page's canonical URL to reference itself.",
            })

    return issues
