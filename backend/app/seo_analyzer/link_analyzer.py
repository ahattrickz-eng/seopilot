"""Module: link_analyzer.
Complete Link SEO checks: broken internal/external links, redirecting links,
empty anchor text, duplicate links, invalid URLs, missing internal links,
and deep internal link depth.
"""

from collections import Counter
from urllib.parse import urlparse

from app.crawler.crawler_manager import normalize_url


def analyze_links(
    page,
    crawled_status_map: dict[str, int | None] | None = None,
    external_status_map: dict[str, int | None] | None = None,
    redirecting_urls: dict[str, list[dict]] | None = None,
    external_redirect_map: dict[str, int] | None = None,
    external_temp_failures: dict[str, str] | None = None,
):
    issues = []

    url = page.get("url", "")
    depth = page.get("depth", 0)
    internal_links = page.get("internal_links") or []
    external_links = page.get("external_links") or []
    link_details = page.get("link_details") or []

    crawled_status_map = crawled_status_map or {}
    external_status_map = external_status_map or {}
    redirecting_urls = redirecting_urls or {}
    external_redirect_map = external_redirect_map or {}
    external_temp_failures = external_temp_failures or {}

    raw_html_by_url: dict[str, str] = {}
    for ld in link_details:
        if isinstance(ld, dict) and ld.get("url") and ld.get("raw_html") and ld["url"] not in raw_html_by_url:
            raw_html_by_url[ld["url"]] = ld["raw_html"]

    # 1. Missing internal links
    if not internal_links:
        issues.append({
            "title": "No internal links found",
            "category": "Link SEO",
            "scope": "page",
            "severity": "Low",
            "page_url": url,
            "current_value": "0 internal links",
            "explanation": "Pages without internal links create crawl dead-ends and fail to pass link equity to other pages.",
            "description": "No internal links were detected on this page.",
            "suggested_fix": "Add contextual internal links pointing to key related pages on your website.",
        })

    # 2. Invalid URL formats
    invalid_links = []
    seen_invalid = set()
    for link in internal_links + external_links:
        if not isinstance(link, str):
            val = str(link)
            if val not in seen_invalid:
                seen_invalid.add(val)
                invalid_links.append(val)
            continue
        parsed = urlparse(link)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            if link not in seen_invalid:
                seen_invalid.add(link)
                invalid_links.append(link)

    if invalid_links:
        issues.append({
            "title": "Invalid link URL",
            "category": "Link SEO",
            "scope": "page",
            "severity": "Medium",
            "page_url": url,
            "current_value": ", ".join(invalid_links[:5]),
            "explanation": "Malformed href values cannot be crawled reliably by search engines.",
            "description": f"{len(invalid_links)} invalid link URL(s) detected.",
            "suggested_fix": "Fix malformed href attributes so every link resolves to a valid HTTP/HTTPS destination.",
            "affected_links": invalid_links[:10],
        })

    # 3. Broken internal links (normalize URL consistently with crawled_status_map)
    broken_internal = []
    seen_broken_int = set()
    for link in internal_links:
        norm_key = normalize_url(link)
        status = crawled_status_map.get(norm_key)
        if status is not None and status >= 400 and norm_key not in seen_broken_int:
            seen_broken_int.add(norm_key)
            broken_internal.append({"url": link, "type": f"HTTP {status}"})

    if broken_internal:
        issues.append({
            "title": "Broken internal links",
            "category": "Link SEO",
            "scope": "page",
            "severity": "High",
            "confidence": "High",
            "occurrence_count": len(broken_internal),
            "page_url": url,
            "current_value": f"{len(broken_internal)} broken internal link(s)",
            "problematic_html": "\n".join(
                raw_html_by_url.get(b["url"], f'<a href="{b["url"]}">...</a>') for b in broken_internal[:3]
            ),
            "expected_value": "All internal <a href> destinations return HTTP 200 OK",
            "explanation": "Broken internal links disrupt user navigation, waste crawl budget, and leak internal PageRank.",
            "description": f"{len(broken_internal)} internal link(s) returned 4xx/5xx errors.",
            "suggested_fix": "Update broken internal links to valid HTTP 200 URLs or remove obsolete links.",
            "affected_links": broken_internal[:10],
        })

    # 4. Broken external links (confirmed HTTP errors after retry; ignore bot protection & transient failures)
    broken_external = []
    seen_broken_ext = set()
    temp_failed_external = []
    seen_temp_ext = set()
    bot_blocked_statuses = {401, 403, 429, 999}
    transient_statuses = {408, 425, 502, 503, 504}
    for link in external_links:
        if link in external_temp_failures:
            if link not in seen_temp_ext:
                seen_temp_ext.add(link)
                temp_failed_external.append({"url": link, "type": external_temp_failures[link]})
            continue
        status = external_status_map.get(link)
        if (
            status is not None
            and status >= 400
            and status not in bot_blocked_statuses
            and status not in transient_statuses
            and link not in seen_broken_ext
        ):
            seen_broken_ext.add(link)
            broken_external.append({"url": link, "type": f"HTTP {status}"})

    if broken_external:
        issues.append({
            "title": "Broken external links",
            "category": "Link SEO",
            "scope": "page",
            "severity": "Medium",
            "confidence": "High",
            "occurrence_count": len(broken_external),
            "page_url": url,
            "current_value": f"{len(broken_external)} broken external link(s)",
            "problematic_html": "\n".join(
                raw_html_by_url.get(b["url"], f'<a href="{b["url"]}">...</a>') for b in broken_external[:3]
            ),
            "expected_value": "All outbound external links resolve to live HTTP 200 pages",
            "explanation": "Outbound links pointing to dead external pages reduce content reliability and user trust.",
            "description": f"{len(broken_external)} external link(s) returned confirmed 4xx/5xx errors.",
            "suggested_fix": "Replace dead outbound URLs with live sources or remove obsolete links.",
            "affected_links": broken_external[:10],
        })

    if temp_failed_external:
        issues.append({
            "title": "Temporary external link check failure",
            "category": "Link SEO",
            "scope": "page",
            "severity": "Info",
            "confidence": "Low",
            "occurrence_count": len(temp_failed_external),
            "page_url": url,
            "current_value": f"{len(temp_failed_external)} external URL(s) timed out or returned transient 502/503/504",
            "problematic_html": "\n".join(
                raw_html_by_url.get(t["url"], f'<a href="{t["url"]}">...</a>') for t in temp_failed_external[:3]
            ),
            "expected_value": "Outbound links respond reliably without timeouts",
            "explanation": "These external URLs experienced temporary timeouts or 502/503/504 errors during verification and are NOT marked permanently broken.",
            "description": f"{len(temp_failed_external)} external link(s) had temporary verification failures.",
            "suggested_fix": "Recheck these external URLs manually or on your next crawl to confirm whether the remote server recovered.",
            "affected_links": temp_failed_external[:10],
        })

    # 5. Redirecting internal links (and external redirect chains >= 2 hops)
    redirect_links = []
    seen_redir = set()
    for link in internal_links:
        norm_key = normalize_url(link)
        chain = redirecting_urls.get(norm_key)
        if chain and norm_key not in seen_redir:
            seen_redir.add(norm_key)
            redirect_links.append({"url": link, "type": f"HTTP {chain[0].get('status_code', 301)} redirect"})

    for link in external_links:
        hops = external_redirect_map.get(link, 0)
        if hops >= 2 and link not in seen_redir:
            seen_redir.add(link)
            redirect_links.append({"url": link, "type": f"{hops} external redirect hops"})

    if redirect_links:
        issues.append({
            "title": "Redirecting internal links",
            "category": "Link SEO",
            "scope": "page",
            "severity": "Low",
            "page_url": url,
            "current_value": f"{len(redirect_links)} internal link(s) trigger redirects",
            "explanation": "Internal links that point to redirecting URLs add extra server hops and slow down crawling.",
            "description": f"{len(redirect_links)} internal link(s) redirect before reaching their final URL.",
            "suggested_fix": "Update internal href links to point directly to the final destination URL.",
            "affected_links": redirect_links[:10],
        })

    # 6. Empty anchor text
    empty_anchor_links = []
    seen_empty = set()
    for link in link_details:
        if not isinstance(link, dict):
            continue
        anchor_text = (link.get("anchor_text") or "").strip()
        link_url = (link.get("url") or "").strip()
        if not anchor_text and link_url and link_url not in seen_empty:
            seen_empty.add(link_url)
            empty_anchor_links.append({
                "url": link_url,
                "type": link.get("type", "unknown"),
            })

    if empty_anchor_links:
        issues.append({
            "title": "Links have empty anchor text",
            "category": "Link SEO",
            "scope": "page",
            "severity": "Low",
            "confidence": "High",
            "occurrence_count": len(empty_anchor_links),
            "page_url": url,
            "current_value": f"{len(empty_anchor_links)} link(s) without visible text or aria-label",
            "problematic_html": "\n".join(
                raw_html_by_url.get(l["url"], f'<a href="{l["url"]}"></a>') for l in empty_anchor_links[:3]
            ),
            "expected_value": 'Visible descriptive anchor text or aria-label="..." on every <a> link',
            "explanation": "Links lacking visible anchor text or an aria-label give search engines and screen readers no context about the linked destination.",
            "description": f"{len(empty_anchor_links)} unique link(s) lack descriptive anchor text.",
            "suggested_fix": "Add clear anchor text or an aria-label attribute to icon-only and image links.",
            "affected_links": empty_anchor_links[:10],
        })

    # 7. Duplicate links (same destination linked >= 4 times on a single page)
    url_counts = Counter(
        (ld.get("url") or "").rstrip("/")
        for ld in link_details
        if isinstance(ld, dict) and ld.get("url")
    )
    excessive_dups = [(u, c) for u, c in url_counts.items() if c >= 4]
    if excessive_dups:
        sample = ", ".join(f"{u} ({c}x)" for u, c in excessive_dups[:2])
        issues.append({
            "title": "Excessive duplicate links on page",
            "category": "Link SEO",
            "scope": "page",
            "severity": "Info",
            "page_url": url,
            "current_value": f"{len(excessive_dups)} URL(s) linked 4+ times ({sample})",
            "explanation": "Linking to the exact same destination repeatedly on one page adds link clutter without passing additional equity.",
            "description": f"{len(excessive_dups)} destination URL(s) appear 4 or more times on this page.",
            "suggested_fix": "Consolidate redundant links where practical and keep anchor text consistent.",
            "affected_links": [{"url": u, "type": f"{c}x on page"} for u, c in excessive_dups[:8]],
        })

    # 8. Deep internal link depth (>= 4 clicks from homepage)
    if depth >= 4:
        issues.append({
            "title": "Deep internal link depth",
            "category": "Link SEO",
            "scope": "page",
            "severity": "Low",
            "page_url": url,
            "current_value": f"Crawl depth: {depth} clicks from homepage",
            "explanation": "Pages buried 4 or more clicks deep from the homepage receive less internal link equity and slower crawl frequency.",
            "description": f"Page is {depth} clicks deep from the homepage.",
            "suggested_fix": "Add links from category hubs, breadcrumbs, or navigation menus so important pages sit within 3 clicks of the homepage.",
        })

    return issues
