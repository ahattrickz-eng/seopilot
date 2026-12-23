"""Module: technical_analyzer.
Technical SEO validation: HTTPS, status codes, redirect chains/loops, canonicals,
mixed content, robots meta directives, and URL structure hygiene.
"""

from urllib.parse import parse_qs, urljoin, urlparse


def _canonical_domain(hostname: str | None) -> str:
    host = (hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def analyze_technical_seo(page):
    issues = []

    url = page.get("url", "")
    status = page.get("status_code")
    canonical = (page.get("canonical") or "").strip()
    canonical_raw = (page.get("canonical_raw") or canonical).strip()
    redirect_chain = page.get("redirect_chain") or []
    redirect_loop = bool(page.get("redirect_loop"))
    mixed_content = page.get("mixed_content_urls") or []
    is_noindex = bool(page.get("is_noindex"))
    is_nofollow_page = bool(page.get("is_nofollow_page"))
    nofollow_links = page.get("nofollow_links") or []

    parsed_url = urlparse(url)

    # 1. Redirect loop
    if redirect_loop:
        issues.append({
            "title": "Redirect loop detected",
            "category": "Technical SEO",
            "scope": "page",
            "severity": "Critical",
            "page_url": url,
            "current_value": page.get("error", "Too many redirects"),
            "explanation": "The URL redirects endlessly or exceeds safe redirect limits, preventing users and crawlers from accessing the page.",
            "description": "Redirect loop or excessive redirects detected.",
            "suggested_fix": "Fix server/CDN redirect rules so the URL resolves directly in a single 301 hop.",
        })

    # 2. Redirect chain (>= 2 hops)
    if len(redirect_chain) >= 2:
        chain_preview = " -> ".join(f"{h.get('status_code')} {h.get('url')}" for h in redirect_chain[:4])
        issues.append({
            "title": "Redirect chain detected",
            "category": "Technical SEO",
            "scope": "page",
            "severity": "Medium",
            "page_url": url,
            "current_value": f"{len(redirect_chain)} hops ({chain_preview})",
            "explanation": "Sequential redirects add latency and dilute crawl efficiency and link equity.",
            "description": f"URL went through {len(redirect_chain)} redirect hops.",
            "suggested_fix": "Update redirects and internal links to point directly to the final canonical URL.",
        })

    # 3. Non-HTTPS page
    if parsed_url.scheme.lower() != "https":
        issues.append({
            "title": "Non-HTTPS page",
            "category": "Technical SEO",
            "scope": "page",
            "severity": "Critical",
            "page_url": url,
            "current_value": url,
            "explanation": "Serving pages over unencrypted HTTP triggers browser security warnings and reduces search trust.",
            "description": "The page is served over insecure HTTP instead of HTTPS.",
            "suggested_fix": "Enable TLS/SSL and permanently 301 redirect all HTTP traffic to HTTPS.",
        })

    # 4. HTTP status errors
    if status is not None and status >= 400:
        sev = "Critical" if status >= 500 else "High"
        issues.append({
            "title": "HTTP status error",
            "category": "Technical SEO",
            "scope": "page",
            "severity": sev,
            "page_url": url,
            "current_value": f"HTTP {status}",
            "explanation": f"The server returned HTTP {status}, preventing crawlers from indexing valid page content.",
            "description": f"Page returned HTTP status code {status}.",
            "suggested_fix": "Fix the server/route error so active pages return HTTP 200, or 301 redirect removed pages.",
        })
        return issues

    # 5. Canonical URL inspection (<head> and HTTP Link header)
    canonical_count = page.get("canonical_count", 1 if canonical_raw else 0)
    canonical_urls = page.get("canonical_urls") or []
    http_canonical = (page.get("http_canonical") or "").strip()
    effective_canonical_raw = canonical_raw or http_canonical

    if canonical_count > 1 and len(set(canonical_urls)) > 1:
        issues.append({
            "title": "Multiple conflicting canonical tags",
            "category": "Technical SEO",
            "scope": "page",
            "severity": "High",
            "page_url": url,
            "current_value": f"{canonical_count} canonical tags ({', '.join(canonical_urls[:3])})",
            "explanation": "Declaring multiple conflicting rel=\"canonical\" tags causes search engines to ignore all canonical directives on the page.",
            "description": f"{canonical_count} conflicting canonical tags found in <head>.",
            "suggested_fix": "Keep strictly one self-referencing or target <link rel=\"canonical\"> tag in <head>.",
        })

    if not effective_canonical_raw:
        issues.append({
            "title": "Missing canonical URL",
            "category": "Technical SEO",
            "scope": "page",
            "severity": "Low",
            "page_url": url,
            "current_value": "No <link rel=\"canonical\"> in <head> or HTTP Link header",
            "explanation": "Adding a self-referencing canonical tag in <head> clarifies the preferred URL and prevents duplicate indexing.",
            "description": "No canonical link tag was detected in the HTML head.",
            "suggested_fix": f"Add <link rel=\"canonical\" href=\"{url}\" /> inside the HTML <head>.",
        })
    else:
        resolved_canonical = urljoin(url, effective_canonical_raw)
        canonical_parsed = urlparse(resolved_canonical)
        if canonical_parsed.scheme not in ("http", "https") or not canonical_parsed.netloc:
            issues.append({
                "title": "Invalid canonical URL",
                "category": "Technical SEO",
                "scope": "page",
                "severity": "Medium",
                "page_url": url,
                "current_value": effective_canonical_raw,
                "explanation": "The canonical href could not be resolved into a valid HTTP/HTTPS URL.",
                "description": "Malformed canonical URL detected.",
                "suggested_fix": f"Set a valid absolute canonical tag: <link rel=\"canonical\" href=\"{url}\" />.",
            })
        elif _canonical_domain(canonical_parsed.hostname) != _canonical_domain(parsed_url.hostname):
            issues.append({
                "title": "Canonical pointing to another domain",
                "category": "Technical SEO",
                "scope": "page",
                "severity": "High",
                "page_url": url,
                "current_value": resolved_canonical,
                "explanation": "This page's canonical tag points to an external domain, instructing search engines not to index this URL.",
                "description": "Canonical URL references a different domain.",
                "suggested_fix": "Verify whether cross-domain canonicalization is intentional; otherwise point canonical to your own domain.",
            })

    # 6. Mixed HTTP/HTTPS content
    if mixed_content:
        issues.append({
            "title": "Mixed HTTP/HTTPS content",
            "category": "Technical SEO",
            "scope": "page",
            "severity": "High",
            "page_url": url,
            "current_value": f"{len(mixed_content)} insecure http:// resource(s)",
            "explanation": "Loading http:// subresources on an https:// page degrades security and can cause browsers to block assets.",
            "description": f"{len(mixed_content)} HTTP resource(s) loaded on an HTTPS page.",
            "suggested_fix": "Update all image, script, stylesheet, and iframe URLs to use https://.",
            "affected_links": [{"url": u, "type": "mixed-content"} for u in mixed_content[:10]],
        })

    # 7. Noindex & Nofollow directives
    if is_noindex:
        is_root = parsed_url.path.strip("/") == ""
        issues.append({
            "title": "Noindex directive detected",
            "category": "Technical SEO",
            "scope": "page",
            "severity": "High" if is_root else "Info",
            "page_url": url,
            "current_value": ", ".join(page.get("robots_directives") or ["noindex"]),
            "explanation": "The page carries a robots 'noindex' directive, excluding it from search engine results.",
            "description": "Page contains a noindex directive.",
            "suggested_fix": "Remove 'noindex' if this page should be indexed in organic search.",
        })

    if is_nofollow_page or nofollow_links:
        detail = (
            "Meta robots nofollow"
            if is_nofollow_page
            else f"{len(nofollow_links)} link(s) with rel=\"nofollow\""
        )
        issues.append({
            "title": "Nofollow directives detected",
            "category": "Technical SEO",
            "scope": "page",
            "severity": "Info",
            "page_url": url,
            "current_value": detail,
            "explanation": "Nofollow directives prevent search engines from passing link equity through marked links.",
            "description": detail,
            "suggested_fix": "Confirm nofollow is used intentionally on external/sponsored links rather than internal navigation.",
        })

    # 8. URL structure hygiene (overly long URLs, uppercase paths, underscores, excessive query params)
    url_warnings = []
    path = parsed_url.path or ""
    if len(url) > 115:
        url_warnings.append(f"length {len(url)} chars (>115)")
    if any(ch.isupper() for ch in path):
        url_warnings.append("uppercase characters in path")
    if "_" in path:
        url_warnings.append("underscores in path (hyphens preferred)")
    qs = parse_qs(parsed_url.query)
    if len(qs) >= 4:
        url_warnings.append(f"{len(qs)} query parameters")

    if url_warnings:
        issues.append({
            "title": "Suboptimal URL structure",
            "category": "Technical SEO",
            "scope": "page",
            "severity": "Info",
            "page_url": url,
            "current_value": "; ".join(url_warnings),
            "explanation": "Clean, lowercase, hyphen-separated URLs are easier for users to read and reduce duplicate-URL risk.",
            "description": f"URL structure notes: {', '.join(url_warnings)}.",
            "suggested_fix": "Prefer concise, lowercase, hyphen-separated slugs for new URLs (use 301 redirects if changing existing live URLs).",
        })

    return issues
