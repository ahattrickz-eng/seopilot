"""Module: onpage_analyzer.
Dedicated On-Page SEO orchestrator covering all On-Page SEO pillars:
- Title & meta tags (including length & duplicate detection)
- Heading structure (H1-H6, empty headings, hierarchy skips)
- Content optimization, word count, keyword relevance/stuffing & near-duplicate content
- Image SEO (alt, broken, oversized, dimensions, WebP/AVIF)
- Internal & external links (broken, redirecting, anchor text, duplicates, depth, orphans)
- Technical SEO (canonicals, robots.txt, sitemap.xml, HTTPS, mixed content, URL hygiene)
- Structured data & social metadata (OG, Twitter Cards, JSON-LD/Microdata/RDFa, hreflang, pagination)
- Mobile SEO (viewport & measurable HTML usability)
- Page performance & Core Web Vitals (true TTFB, HTML load time, render-blocking, compression, caching, + optional Google PageSpeed Insights CrUX/Lighthouse CWV)
"""

from datetime import datetime, timezone
import hashlib
import statistics

import httpx

from app.seo_analyzer.text_metrics import count_words
from app.config.settings import settings
from app.crawler.crawler_manager import normalize_url
from app.seo_analyzer.advanced_analyzer import analyze_advanced_seo
from app.seo_analyzer.content_analyzer import analyze_content, extract_top_keywords
from app.seo_analyzer.image_analyzer import analyze_images
from app.seo_analyzer.link_analyzer import analyze_links
from app.seo_analyzer.mobile_analyzer import analyze_mobile_seo
from app.seo_analyzer.performance_analyzer import analyze_performance_seo
from app.seo_analyzer.seo_scorer import (
    calculate_category_scores,
    calculate_page_score,
    get_seo_grade,
)
from app.seo_analyzer.technical_analyzer import analyze_technical_seo
from app.utils.logger import logger


def fetch_pagespeed_cwv(url: str) -> dict:
    """
    Fetch real Core Web Vitals (FCP, LCP, CLS, INP, TTFB) from Google PageSpeed Insights API.
    Works without a key on Google's small shared quota; GOOGLE_PAGESPEED_API_KEY raises the limit.
    Never fabricates metrics.
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    api_key = (settings.GOOGLE_PAGESPEED_API_KEY or "").strip()
    if not url:
        return {"available": False, "data_source": "No URL", "last_updated": now_iso, "metrics": None}

    params = {"url": url, "strategy": "mobile", "category": "performance"}
    if api_key:
        params["key"] = api_key
    key_note = "" if api_key else " - no API key, shared quota"

    try:
        resp = httpx.get(
            "https://www.googleapis.com/pagespeedonline/v5/runPagespeed",
            params=params,
            timeout=60,
        )
        if resp.status_code != 200:
            hint = (
                " - daily free limit reached; add a free GOOGLE_PAGESPEED_API_KEY in backend/.env"
                if resp.status_code == 429 and not api_key else ""
            )
            return {
                "available": False,
                "data_source": f"Google PageSpeed Insights API (HTTP {resp.status_code}){hint}",
                "last_updated": now_iso,
                "metrics": None,
            }

        payload = resp.json()
        lh = payload.get("lighthouseResult") or {}
        audits = lh.get("audits") or {}
        loading_exp = (payload.get("loadingExperience") or {}).get("metrics") or {}

        def _audit_num(key: str):
            val = (audits.get(key) or {}).get("numericValue")
            return round(val, 2) if isinstance(val, (int, float)) else None

        perf_score_raw = ((lh.get("categories") or {}).get("performance") or {}).get("score")
        perf_score = round(perf_score_raw * 100) if isinstance(perf_score_raw, (int, float)) else None

        inp_field = (loading_exp.get("INTERACTION_TO_NEXT_PAINT") or {}).get("percentile")

        return {
            "available": True,
            "data_source": f"Google PageSpeed Insights API (Lighthouse + CrUX){key_note}",
            "last_updated": now_iso,
            "metrics": {
                "performance_score": perf_score,
                "fcp_ms": _audit_num("first-contentful-paint"),
                "lcp_ms": _audit_num("largest-contentful-paint"),
                "cls": _audit_num("cumulative-layout-shift"),
                "tbt_ms": _audit_num("total-blocking-time"),
                "inp_ms": inp_field,
                "ttfb_ms": _audit_num("server-response-time"),
            },
        }
    except Exception as err:
        logger.debug("PageSpeed Insights fetch skipped for %s: %s", url, err)
        return {
            "available": False,
            "data_source": f"Google PageSpeed Insights API unavailable ({err})",
            "last_updated": now_iso,
            "metrics": None,
        }


def _shingles(text: str, k: int = 5) -> set[str]:
    words = [w for w in (text or "").lower().split() if len(w) > 2]
    if len(words) < k:
        return set()
    return {" ".join(words[i : i + k]) for i in range(len(words) - k + 1)}


def _run_site_wide_onpage_checks(pages: list[dict], meta: dict) -> list[dict]:
    """Website-level cross-page On-Page & Technical checks (scope='website')."""
    issues = []
    start_url = meta.get("start_url") or ""

    # 1. Missing, invalid, or site-blocking robots.txt
    if meta.get("robots_txt_invalid"):
        issues.append({
            "title": "Invalid robots.txt file",
            "category": "Technical SEO",
            "pillar": "on_page",
            "scope": "website",
            "severity": "Medium",
            "page_url": meta.get("robots_txt_url") or start_url,
            "current_value": meta.get("robots_txt_error") or "Invalid robots.txt syntax",
            "explanation": "The robots.txt endpoint returned invalid or non-directive content, which can confuse search engine crawlers.",
            "description": meta.get("robots_txt_error") or "Invalid robots.txt detected.",
            "suggested_fix": "Serve a plain-text robots.txt containing valid User-agent, Allow/Disallow, and Sitemap directives.",
        })
    elif not meta.get("robots_txt_found"):
        issues.append({
            "title": "Missing robots.txt",
            "category": "Technical SEO",
            "pillar": "on_page",
            "scope": "website",
            "severity": "Low",
            "page_url": meta.get("robots_txt_url") or start_url,
            "current_value": "robots.txt not found (HTTP 404)",
            "explanation": "A robots.txt file helps crawlers manage crawl rules and locate your XML sitemap.",
            "description": "No robots.txt file was found at the domain root.",
            "suggested_fix": "Add a robots.txt file at the site root declaring User-agent rules and your sitemap URL.",
        })

    # 2. Missing or invalid sitemap.xml
    if meta.get("sitemap_invalid"):
        issues.append({
            "title": "Invalid XML sitemap",
            "category": "Technical SEO",
            "pillar": "on_page",
            "scope": "website",
            "severity": "Medium",
            "page_url": meta.get("sitemap_url") or start_url,
            "current_value": meta.get("sitemap_error") or "Malformed sitemap.xml",
            "explanation": "An invalid or malformed XML sitemap prevents search engines from parsing your listed URLs.",
            "description": meta.get("sitemap_error") or "Invalid XML sitemap detected.",
            "suggested_fix": "Fix XML syntax errors so sitemap.xml uses valid <urlset> or <sitemapindex> schema.",
        })
    elif not meta.get("sitemap_found"):
        issues.append({
            "title": "Missing XML sitemap",
            "category": "Technical SEO",
            "pillar": "on_page",
            "scope": "website",
            "severity": "Low",
            "page_url": meta.get("sitemap_url") or start_url,
            "current_value": "sitemap.xml not found",
            "explanation": "An XML sitemap helps search engines discover deep product, blog, and category URLs faster.",
            "description": "No valid XML sitemap was detected.",
            "suggested_fix": "Generate a sitemap.xml listing canonical indexable pages and reference it in robots.txt.",
        })

    # 3. Duplicate titles, duplicate meta descriptions (case-insensitive), exact & near-duplicate content
    title_map: dict[str, tuple[str, list[str]]] = {}
    desc_map: dict[str, tuple[str, list[str]]] = {}
    content_hash_map: dict[str, list[str]] = {}
    page_shingles: list[tuple[str, set[str]]] = []

    for page in pages:
        if (page.get("status_code") or 500) >= 400:
            continue
        p_url = page.get("url", "")
        title = (page.get("title") or "").strip()
        desc = (page.get("meta_description") or "").strip()
        # Use boilerplate-reduced main_content for accurate duplicate content detection
        body = (page.get("main_content") or page.get("content") or "").strip()
        words = count_words(body) if body else page.get("word_count", 0)

        if title:
            tk = title.lower()
            if tk not in title_map:
                title_map[tk] = (title, [p_url])
            else:
                title_map[tk][1].append(p_url)
        if desc:
            dk = desc.lower()
            if dk not in desc_map:
                desc_map[dk] = (desc, [p_url])
            else:
                desc_map[dk][1].append(p_url)
        if words >= 50 and body:
            normalized_body = " ".join(body.lower().split())
            digest = hashlib.sha256(normalized_body.encode("utf-8", errors="ignore")).hexdigest()
            content_hash_map.setdefault(digest, []).append(p_url)
            if len(page_shingles) < 80:
                sh = _shingles(normalized_body, k=5)
                if len(sh) >= 20:
                    page_shingles.append((p_url, sh))

    dup_title_pages = []
    dup_title_samples = []
    for orig_title, urls in title_map.values():
        unique_urls = list(dict.fromkeys(urls))
        if len(unique_urls) > 1:
            dup_title_pages.extend(unique_urls)
            dup_title_samples.append(f'"{orig_title[:55]}" ({len(unique_urls)} pages)')

    if dup_title_pages:
        unique_pages = list(dict.fromkeys(dup_title_pages))
        issues.append({
            "title": "Duplicate page titles",
            "category": "On-Page SEO",
            "pillar": "on_page",
            "scope": "website",
            "severity": "Medium",
            "page_url": unique_pages[0],
            "affected_pages": unique_pages,
            "current_value": "; ".join(dup_title_samples[:3]),
            "explanation": "Multiple distinct pages share identical <title> tags, creating keyword cannibalization and ambiguous search listings.",
            "description": f"{len(unique_pages)} page(s) share duplicate page titles.",
            "suggested_fix": "Write a unique, topic-specific <title> tag for each indexable page.",
        })

    dup_desc_pages = []
    dup_desc_samples = []
    for orig_desc, urls in desc_map.values():
        unique_urls = list(dict.fromkeys(urls))
        if len(unique_urls) > 1:
            dup_desc_pages.extend(unique_urls)
            dup_desc_samples.append(f'"{orig_desc[:55]}" ({len(unique_urls)} pages)')

    if dup_desc_pages:
        unique_pages = list(dict.fromkeys(dup_desc_pages))
        issues.append({
            "title": "Duplicate meta descriptions",
            "category": "On-Page SEO",
            "pillar": "on_page",
            "scope": "website",
            "severity": "Medium",
            "page_url": unique_pages[0],
            "affected_pages": unique_pages,
            "current_value": "; ".join(dup_desc_samples[:3]),
            "explanation": "Identical meta descriptions across different pages miss opportunities to tailor snippets to each page's search intent.",
            "description": f"{len(unique_pages)} page(s) share duplicate meta descriptions.",
            "suggested_fix": "Write unique meta descriptions summarizing each page's specific topic.",
        })

    dup_content_pages = []
    dup_content_groups = 0
    for urls in content_hash_map.values():
        unique_urls = list(dict.fromkeys(urls))
        if len(unique_urls) > 1:
            dup_content_groups += 1
            dup_content_pages.extend(unique_urls)

    exact_dup_set = set(dup_content_pages)
    if dup_content_pages:
        unique_pages = list(dict.fromkeys(dup_content_pages))
        issues.append({
            "title": "Duplicate page content",
            "category": "On-Page SEO",
            "pillar": "on_page",
            "scope": "website",
            "severity": "High",
            "page_url": unique_pages[0],
            "affected_pages": unique_pages,
            "current_value": f"{len(unique_pages)} page(s) across {dup_content_groups} identical content group(s)",
            "explanation": "Multiple distinct URLs publish identical body content, splitting ranking signals across competing URLs.",
            "description": f"{len(unique_pages)} page(s) contain duplicate body content.",
            "suggested_fix": "Consolidate duplicate pages with 301 redirects or rel=\"canonical\", or write original content for each URL.",
        })

    # Near-duplicate content detection (Jaccard shingle similarity >= 85% excluding exact duplicates)
    near_dup_pages = []
    near_dup_max_sim = 0.0
    for i in range(len(page_shingles)):
        u1, s1 = page_shingles[i]
        for j in range(i + 1, len(page_shingles)):
            u2, s2 = page_shingles[j]
            if u1 in exact_dup_set and u2 in exact_dup_set:
                continue
            union = len(s1 | s2)
            if union:
                sim = len(s1 & s2) / union
                if sim >= 0.85:
                    near_dup_max_sim = max(near_dup_max_sim, sim)
                    near_dup_pages.extend([u1, u2])

    if near_dup_pages:
        unique_near = list(dict.fromkeys(near_dup_pages))
        issues.append({
            "title": "Near-duplicate page content detected",
            "category": "On-Page SEO",
            "pillar": "on_page",
            "scope": "website",
            "severity": "Medium",
            "confidence": "Medium",
            "page_url": unique_near[0],
            "affected_pages": unique_near,
            "current_value": f"{len(unique_near)} page(s) share up to {round(near_dup_max_sim * 100)}% main-content overlap",
            "expected_value": "Each indexable page provides unique primary copy (< 85% overlap)",
            "explanation": "Pages with highly overlapping main content compete against each other in search rankings and dilute topical authority.",
            "description": f"{len(unique_near)} page(s) have highly similar body copy (>= 85% overlap).",
            "suggested_fix": "Differentiate each page with unique copy, product/service specifics, or consolidate with rel=\"canonical\".",
        })

    # 4. Duplicate URLs
    dup_url_groups = meta.get("duplicate_url_groups") or {}
    if dup_url_groups:
        affected_norm = list(dup_url_groups.keys())
        sample_variants = []
        for norm, variants in list(dup_url_groups.items())[:4]:
            sample_variants.extend([{"url": v, "type": "duplicate-variant"} for v in variants[:3]])
        issues.append({
            "title": "Duplicate URLs detected",
            "category": "Technical SEO",
            "pillar": "on_page",
            "scope": "website",
            "severity": "Medium",
            "page_url": affected_norm[0],
            "affected_pages": affected_norm,
            "current_value": f"{len(affected_norm)} URL(s) linked via multiple variants (e.g., /index.php, trailing slashes, or query params)",
            "explanation": "Referencing the same page via multiple URL variants splits crawl budget and link equity.",
            "description": f"{len(affected_norm)} page(s) were linked via duplicate URL variants.",
            "suggested_fix": "Standardize all internal links to one canonical URL format and 301 redirect alternate variants.",
            "affected_links": sample_variants[:10],
        })

    # 5. Orphan pages
    inbound_links = meta.get("inbound_links") or {}
    orphan_pages = []
    for page in pages:
        p_url = page.get("url", "")
        if not p_url or p_url == start_url or (page.get("status_code") or 500) >= 400:
            continue
        if len(inbound_links.get(p_url) or []) == 0:
            orphan_pages.append(p_url)

    if orphan_pages:
        issues.append({
            "title": "Orphan pages detected",
            "category": "Link SEO",
            "pillar": "on_page",
            "scope": "website",
            "severity": "Low",
            "page_url": orphan_pages[0],
            "affected_pages": orphan_pages,
            "current_value": f"{len(orphan_pages)} page(s) with 0 internal inbound links in crawl scope",
            "explanation": "Orphan pages discovered via sitemap or redirects without internal links are harder for users and crawlers to find.",
            "description": f"{len(orphan_pages)} crawled page(s) had no internal inbound links.",
            "suggested_fix": "Add internal links pointing to valuable orphan pages from navigation menus or related content.",
        })

    return issues


def _enrich_page_issue_diagnostics(issue: dict, page: dict):
    """Ensure every page issue carries problematic_html, expected_value, and occurrence_count."""
    t_lower = str(issue.get("title") or "").lower()
    url = page.get("url", "")

    if not issue.get("problematic_html"):
        if "title" in t_lower and "open graph" not in t_lower:
            issue["problematic_html"] = page.get("title_html") or "<!-- Missing <title> tag in <head> -->"
        elif "meta description" in t_lower:
            issue["problematic_html"] = page.get("meta_description_html") or '<!-- Missing <meta name="description"> in <head> -->'
        elif "canonical" in t_lower:
            issue["problematic_html"] = page.get("canonical_html") or '<!-- Missing <link rel="canonical"> in <head> -->'
        elif "viewport" in t_lower:
            issue["problematic_html"] = page.get("viewport_html") or '<!-- Missing <meta name="viewport"> in <head> -->'
        elif "multiple h1" in t_lower:
            issue["problematic_html"] = "\n".join(page.get("h1_htmls") or []) or "Multiple <h1> tags"
        elif "missing h1" in t_lower:
            issue["problematic_html"] = "<!-- No <h1> heading found in page body -->"
        elif "empty heading" in t_lower:
            issue["problematic_html"] = "\n".join(page.get("empty_heading_htmls") or []) or "<h1></h1>"
        elif "mixed" in t_lower:
            issue["problematic_html"] = "\n".join((page.get("mixed_content_urls") or [])[:3])
        elif "render-blocking" in t_lower:
            bs = (page.get("render_blocking_scripts") or [])[:2]
            bc = (page.get("render_blocking_styles") or [])[:2]
            snippets = [f'<script src="{s}"></script>' for s in bs] + [f'<link rel="stylesheet" href="{c}">' for c in bc]
            issue["problematic_html"] = "\n".join(snippets)
        elif "json-ld" in t_lower or "schema" in t_lower:
            issue["problematic_html"] = '<script type="application/ld+json">...</script>'

    if not issue.get("expected_value"):
        if "title" in t_lower and "open graph" not in t_lower:
            issue["expected_value"] = f"One unique <title> tag (about {settings.TITLE_MIN_PIXELS}-{settings.TITLE_MAX_PIXELS} px wide in Google, roughly 30-60 characters in English)"
        elif "meta description" in t_lower:
            issue["expected_value"] = f"One unique <meta name=\"description\"> (about {settings.META_DESC_MIN_PIXELS}-{settings.META_DESC_MAX_PIXELS} px wide in Google, roughly 70-155 characters in English)"
        elif "canonical" in t_lower:
            issue["expected_value"] = f'<link rel="canonical" href="{url}" />'
        elif "viewport" in t_lower:
            issue["expected_value"] = '<meta name="viewport" content="width=device-width, initial-scale=1.0" />'
        elif "h1" in t_lower:
            issue["expected_value"] = "Exactly 1 descriptive <h1> heading per page"
        elif "heading hierarchy" in t_lower:
            issue["expected_value"] = "Sequential heading levels (H1 -> H2 -> H3) without skips"
        elif "word count" in t_lower or "empty page" in t_lower:
            issue["expected_value"] = f">= {settings.LOW_WORD_COUNT_THRESHOLD} words of original visible content"
        elif "ttfb" in t_lower:
            issue["expected_value"] = "Median TTFB < 800 ms"
        elif "loading time" in t_lower:
            issue["expected_value"] = "HTML response time < 2500 ms"
        elif "http status" in t_lower:
            issue["expected_value"] = "HTTP 200 OK"
        elif "non-https" in t_lower or "mixed" in t_lower:
            issue["expected_value"] = "All pages and assets served over HTTPS"
        elif "json-ld" in t_lower or "schema" in t_lower:
            issue["expected_value"] = 'Valid JSON-LD with "@context": "https://schema.org" and valid "@type"'
        elif "open graph" in t_lower:
            issue["expected_value"] = "Complete og:title, og:description, og:image, og:url, and og:type tags"
        elif "twitter" in t_lower:
            issue["expected_value"] = 'Valid <meta name="twitter:card" content="summary_large_image" /> with title/description/image'
        else:
            issue["expected_value"] = issue.get("suggested_fix") or "Compliant HTML markup"

    if not issue.get("occurrence_count"):
        issue["occurrence_count"] = 1


def run_onpage_analysis(
    pages: list[dict],
    meta: dict,
    external_status_map: dict[str, int | None],
    external_redirect_map: dict[str, int],
    image_sizes: dict[str, int],
    image_statuses: dict[str, int | None],
    consolidate_fn,
    external_temp_failures: dict[str, str] | None = None,
) -> dict:
    """Execute complete On-Page SEO analysis across all crawled pages."""
    crawled_status_map: dict[str, int | None] = {}
    langs_found = set()
    for p in pages:
        p_url = normalize_url(p.get("url") or "")
        crawled_status_map[p_url] = p.get("status_code")
        req_url = normalize_url(p.get("requested_url") or "")
        if req_url and req_url not in crawled_status_map:
            crawled_status_map[req_url] = p.get("status_code")
        if p.get("html_lang"):
            langs_found.add(p["html_lang"].split("-")[0].lower())

    site_has_multilingual = len(langs_found) > 1
    redirecting_urls = meta.get("redirecting_urls") or {}

    raw_issues: list[dict] = []
    page_analyses: list[dict] = []
    all_internal_links = set()
    all_external_links = set()

    for page in pages:
        status_code = page.get("status_code")
        page_url = page.get("url", "")
        page_issues = []

        if status_code is None:
            if page.get("redirect_loop"):
                page_issues.append({
                    "title": "Redirect loop detected",
                    "category": "Technical SEO",
                    "scope": "page",
                    "severity": "Critical",
                    "page_url": page_url,
                    "current_value": page.get("error", "Redirect loop"),
                    "explanation": "The URL entered a redirect loop and could not be loaded.",
                    "description": "Redirect loop detected while fetching this page.",
                    "suggested_fix": "Inspect server/CDN redirect rules to eliminate cyclic redirects.",
                })
            else:
                page_issues.append({
                    "title": "Unable to crawl page",
                    "category": "Technical SEO",
                    "scope": "page",
                    "severity": "Critical",
                    "page_url": page_url,
                    "current_value": page.get("error", "Connection failed"),
                    "explanation": "The crawler could not retrieve a valid HTTP response from this page.",
                    "description": "The crawler could not retrieve this page.",
                    "suggested_fix": "Verify server availability, DNS, SSL certificate, and firewall rules.",
                })
        elif status_code >= 400:
            page_issues.extend(analyze_technical_seo(page))
        else:
            all_internal_links.update(page.get("internal_links") or [])
            all_external_links.update(page.get("external_links") or [])

            page_issues.extend(analyze_technical_seo(page))
            page_issues.extend(analyze_content(page))
            page_issues.extend(
                analyze_images(page, image_sizes=image_sizes, image_statuses=image_statuses)
            )
            page_issues.extend(
                analyze_links(
                    page,
                    crawled_status_map=crawled_status_map,
                    external_status_map=external_status_map,
                    redirecting_urls=redirecting_urls,
                    external_redirect_map=external_redirect_map,
                    external_temp_failures=external_temp_failures,
                )
            )
            page_issues.extend(
                analyze_advanced_seo(page, site_has_multilingual=site_has_multilingual)
            )
            page_issues.extend(analyze_mobile_seo(page))
            page_issues.extend(analyze_performance_seo(page))

        for item in page_issues:
            item["pillar"] = "on_page"
            _enrich_page_issue_diagnostics(item, page)

        raw_issues.extend(page_issues)

        images_list = page.get("images") or []
        missing_alt_count = sum(
            1 for img in images_list
            if isinstance(img, dict) and img.get("alt") is None
        )
        headings = page.get("headings") or {}
        og = page.get("open_graph") or {}

        page_analyses.append({
            "url": page_url,
            "status_code": status_code,
            "depth": page.get("depth", 0),
            "ttfb_ms": page.get("ttfb_ms"),
            "ttfb_samples_ms": page.get("ttfb_samples_ms") or [],
            "load_time_ms": page.get("load_time_ms"),
            "html_size_kb": round((page.get("html_size_bytes") or 0) / 1024, 1),
            "title": (page.get("title") or "")[:160],
            "title_length": len((page.get("title") or "").strip()),
            "meta_description": (page.get("meta_description") or "")[:220],
            "meta_description_length": len((page.get("meta_description") or "").strip()),
            "canonical": page.get("canonical") or page.get("http_canonical") or "",
            "h1_count": len(headings.get("h1") or []),
            "h2_count": len(headings.get("h2") or []),
            "word_count": page.get("word_count", 0),
            "top_keywords": extract_top_keywords(page.get("content") or "", limit=5),
            "internal_links_count": len(page.get("internal_links") or []),
            "external_links_count": len(page.get("external_links") or []),
            "images_count": len(images_list),
            "missing_alt_count": missing_alt_count,
            "has_schema": bool(
                page.get("json_ld_count", 0) > 0
                or page.get("microdata_types")
                or page.get("rdfa_types")
            ),
            "has_og": bool(og.get("title") and og.get("description")),
            "has_viewport": bool(page.get("viewport")),
            "is_noindex": bool(page.get("is_noindex")),
            "redirect_hops": len(page.get("redirect_chain") or []),
            "issue_count": len(page_issues),
            "occurrence_count": sum(int(pi.get("occurrence_count") or 1) for pi in page_issues),
            "issues": [
                {
                    "title": pi.get("title"),
                    "severity": pi.get("severity"),
                    "category": pi.get("category"),
                    "confidence": pi.get("confidence", "High"),
                    "current_value": pi.get("current_value", ""),
                    "problematic_html": (pi.get("problematic_html") or "")[:360],
                    "expected_value": pi.get("expected_value", ""),
                    "explanation": pi.get("explanation") or pi.get("description", ""),
                    "suggested_fix": pi.get("suggested_fix", ""),
                    "occurrence_count": int(pi.get("occurrence_count") or 1),
                }
                for pi in page_issues[:35]
            ],
            "score": calculate_page_score(page_issues),
        })

    # Website-level On-Page checks
    raw_issues.extend(_run_site_wide_onpage_checks(pages, meta))

    # Optional real Core Web Vitals via Google PageSpeed Insights API (only when key is set)
    cwv_report = fetch_pagespeed_cwv(meta.get("start_url") or "")
    if cwv_report.get("available") and cwv_report.get("metrics"):
        m = cwv_report["metrics"]
        start_u = meta.get("start_url") or ""
        if m.get("lcp_ms") and m["lcp_ms"] > 2500:
            raw_issues.append({
                "title": "Poor Largest Contentful Paint (LCP)",
                "category": "Performance SEO",
                "pillar": "on_page",
                "scope": "website",
                "severity": "High" if m["lcp_ms"] > 4000 else "Medium",
                "page_url": start_u,
                "current_value": f"LCP: {round(m['lcp_ms'])} ms (Google PageSpeed Insights; target <= 2500 ms)",
                "explanation": "Measured Largest Contentful Paint exceeds Google's 'Good' threshold of 2.5 seconds.",
                "description": f"Measured mobile LCP is {round(m['lcp_ms'])} ms.",
                "suggested_fix": "Preload hero images, optimize server TTFB, and remove render-blocking CSS/JS.",
            })
        if m.get("cls") is not None and m["cls"] > 0.1:
            raw_issues.append({
                "title": "Excessive Cumulative Layout Shift (CLS)",
                "category": "Performance SEO",
                "pillar": "on_page",
                "scope": "website",
                "severity": "High" if m["cls"] > 0.25 else "Medium",
                "page_url": start_u,
                "current_value": f"CLS: {m['cls']} (Google PageSpeed Insights; target <= 0.1)",
                "explanation": "Measured Cumulative Layout Shift indicates visible elements shifting during page load.",
                "description": f"Measured mobile CLS is {m['cls']}.",
                "suggested_fix": "Set explicit width/height attributes on all images, embeds, and ad slots.",
            })

    issues = consolidate_fn(raw_issues)
    category_scores = calculate_category_scores(issues)
    overall_score = category_scores["overall"]

    severity_counts = {
        "critical": sum(1 for i in issues if i["severity"] == "Critical"),
        "high": sum(1 for i in issues if i["severity"] == "High"),
        "medium": sum(1 for i in issues if i["severity"] == "Medium"),
        "low": sum(1 for i in issues if i["severity"] == "Low"),
        "info": sum(1 for i in issues if i["severity"] == "Info"),
    }

    ttfb_values = [p["ttfb_ms"] for p in page_analyses if isinstance(p.get("ttfb_ms"), (int, float))]
    avg_ttfb_ms = round(sum(ttfb_values) / len(ttfb_values)) if ttfb_values else None
    median_ttfb_ms = round(statistics.median(ttfb_values)) if ttfb_values else None

    return {
        "score": overall_score,
        "grade": get_seo_grade(overall_score),
        "category_scores": category_scores,
        "issues": issues,
        "raw_occurrences": sum(int(i.get("total_occurrences") or 1) for i in issues),
        "page_analyses": page_analyses,
        "cwv": cwv_report,
        "internal_links_count": len(all_internal_links),
        "external_links_count": len(all_external_links),
        "avg_ttfb_ms": avg_ttfb_ms,
        "median_ttfb_ms": median_ttfb_ms,
        "severity_counts": severity_counts,
        "website_issues": sum(1 for i in issues if i.get("scope") == "website"),
        "page_issues": sum(1 for i in issues if i.get("scope") != "website"),
        "last_updated": datetime.now(timezone.utc).isoformat(),
    }
