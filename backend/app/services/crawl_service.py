"""Module: crawl_service.
Orchestrates full-site crawling, dedicated On-Page SEO analysis (onpage_analyzer),
dedicated Off-Page SEO analysis (offpage_analyzer), confidence/group classification,
affected-page vs occurrence consolidation, and multi-category SEO report generation.
"""

from concurrent.futures import ThreadPoolExecutor

from app.seo_analyzer.tech_detector import detect_technologies
from app.config.settings import settings
from app.crawler.crawler_manager import crawl_website
from app.crawler.request_fetcher import check_url_status, create_http_client
from app.seo_analyzer.offpage_analyzer import run_offpage_analysis
from app.seo_analyzer.optimization_modules import run_optimization_modules
from app.seo_analyzer.onpage_analyzer import (
    _run_site_wide_onpage_checks as _run_site_wide_checks,
    run_onpage_analysis,
)

SEVERITY_ORDER = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3, "Info": 4}
VALID_SEVERITIES = {"Critical", "High", "Medium", "Low", "Info"}

HIGH_CONFIDENCE_KEYWORDS = (
    "missing page title",
    "multiple title",
    "missing meta description",
    "multiple meta description",
    "missing canonical",
    "invalid canonical",
    "multiple conflicting canonical",
    "canonical pointing to another domain",
    "http status error",
    "redirect loop",
    "redirect chain",
    "non-https",
    "mixed http/https",
    "missing h1",
    "multiple h1",
    "empty heading",
    "improper heading hierarchy",
    "broken internal",
    "broken external",
    "broken images",
    "missing image alt",
    "missing image dimensions",
    "missing viewport",
    "invalid viewport",
    "malformed json-ld",
    "invalid or malformed json-ld",
    "missing robots.txt",
    "invalid robots.txt",
    "missing xml sitemap",
    "invalid xml sitemap",
    "duplicate page titles",
    "duplicate meta descriptions",
    "duplicate page content",
    "duplicate urls",
    "empty anchor text",
    "empty page content",
    "noindex",
)

LOW_CONFIDENCE_KEYWORDS = (
    "temporary external link",
    "empty image alt",
    "missing h2",
    "webp / avif",
    "caching header",
    "compression opportunity",
    "suboptimal url structure",
    "core web vitals optimization indicators",
    "missing open graph",
    "missing twitter card",
    "missing structured data",
    "missing hreflang",
    "pagination link tags",
    "missing localbusiness",
    "orphan pages",
    "nofollow directives",
)


def normalize_severity(value: str | None) -> str:
    raw = str(value or "Low").strip().lower()
    if raw == "critical":
        return "Critical"
    if raw == "high":
        return "High"
    if raw in ("medium", "warning"):
        return "Medium"
    if raw == "info":
        return "Info"
    return "Low"


def classify_issue_group(severity: str) -> str:
    """Separate Critical Errors (Critical/High), Warnings (Medium), and Recommendations (Low/Info)."""
    sev = normalize_severity(severity)
    if sev in ("Critical", "High"):
        return "critical_error"
    if sev == "Medium":
        return "warning"
    return "recommendation"


def infer_confidence(issue: dict) -> str:
    """Assign High, Medium, or Low detection confidence based on signal determinism."""
    explicit = str(issue.get("confidence") or "").strip().title()
    if explicit in ("High", "Medium", "Low"):
        return explicit

    t = str(issue.get("title") or "").lower()
    if any(k in t for k in LOW_CONFIDENCE_KEYWORDS):
        return "Low"
    if any(k in t for k in HIGH_CONFIDENCE_KEYWORDS):
        return "High"
    return "Medium"


def consolidate_issues(raw_issues: list[dict]) -> list[dict]:
    """
    Deduplicate repeated issues into unique, readable, severity-sorted groups:
    - Distinguishes exact unique affected_pages_count from total_occurrences
    - Classifies issue_group ('critical_error' | 'warning' | 'recommendation')
    - Attaches confidence ('High' | 'Medium' | 'Low')
    - Preserves problematic_html, expected_value, and per-URL affected_page_details
    """
    groups = {}

    for issue in raw_issues:
        if not isinstance(issue, dict):
            continue

        title = str(issue.get("title") or "SEO issue").strip()
        category = str(issue.get("category") or "Technical SEO").strip()
        pillar = "off_page" if issue.get("pillar") == "off_page" or category == "Off-Page SEO" else "on_page"
        severity = normalize_severity(issue.get("severity"))
        scope = "website" if issue.get("scope") == "website" else "page"
        confidence = infer_confidence(issue)
        page_url = str(issue.get("page_url") or "").strip()
        occ = max(1, int(issue.get("occurrence_count") or 1))

        key = (title, category, scope, pillar)

        incoming_pages = []
        if isinstance(issue.get("affected_pages"), list):
            for p in issue["affected_pages"]:
                if isinstance(p, str) and p.strip():
                    incoming_pages.append(p.strip())
        if page_url:
            incoming_pages.append(page_url)

        detected_val = str(issue.get("current_value") or "")
        prob_html = str(issue.get("problematic_html") or "")
        expected_val = str(issue.get("expected_value") or issue.get("suggested_fix") or "")

        if key not in groups:
            unique_pages = list(dict.fromkeys(incoming_pages))
            affected_links = []
            seen_links = set()

            for link in issue.get("affected_links") or []:
                link_key = (
                    link if isinstance(link, str)
                    else f"{link.get('url', '')}|{link.get('type', '')}"
                )
                if link_key and link_key not in seen_links:
                    seen_links.add(link_key)
                    affected_links.append(link)

            explanation = str(
                issue.get("explanation") or issue.get("description") or ""
            ).strip()

            page_details = []
            seen_detail_urls = set()
            if page_url:
                seen_detail_urls.add(page_url)
                page_details.append({
                    "url": page_url,
                    "detected_value": detected_val,
                    "problematic_html": prob_html[:320],
                    "occurrences": occ,
                })

            pages_cnt = len(unique_pages) or 1
            entry = {
                "title": title,
                "category": category,
                "pillar": pillar,
                "scope": scope,
                "severity": severity,
                "issue_group": classify_issue_group(severity),
                "confidence": confidence,
                "page_url": unique_pages[0] if unique_pages else "",
                "affected_pages": unique_pages,
                "affected_pages_count": pages_cnt,
                "affected_count": pages_cnt,
                "total_occurrences": max(occ, pages_cnt) if scope == "website" else occ,
                "current_value": detected_val,
                "problematic_html": prob_html[:420],
                "expected_value": expected_val,
                "explanation": explanation,
                "description": explanation,
                "suggested_fix": str(issue.get("suggested_fix") or ""),
                "affected_page_details": page_details,
            }
            if affected_links:
                entry["affected_links"] = affected_links[:15]

            groups[key] = (entry, seen_links, seen_detail_urls)
        else:
            entry, seen_links, seen_detail_urls = groups[key]

            # Keep highest severity encountered across pages for the same issue
            if SEVERITY_ORDER.get(severity, 5) < SEVERITY_ORDER.get(entry["severity"], 5):
                entry["severity"] = severity
                entry["issue_group"] = classify_issue_group(severity)
                if detected_val:
                    entry["current_value"] = detected_val
                if prob_html:
                    entry["problematic_html"] = prob_html[:420]
                if issue.get("explanation") or issue.get("description"):
                    exp = str(issue.get("explanation") or issue.get("description")).strip()
                    entry["explanation"] = exp
                    entry["description"] = exp

            if not entry["problematic_html"] and prob_html:
                entry["problematic_html"] = prob_html[:420]

            for p in incoming_pages:
                if p not in entry["affected_pages"]:
                    entry["affected_pages"].append(p)
            pages_cnt = len(entry["affected_pages"]) or 1
            entry["affected_pages_count"] = pages_cnt
            entry["affected_count"] = pages_cnt
            entry["total_occurrences"] = int(entry.get("total_occurrences") or 0) + occ

            if page_url and page_url not in seen_detail_urls and len(entry["affected_page_details"]) < 40:
                seen_detail_urls.add(page_url)
                entry["affected_page_details"].append({
                    "url": page_url,
                    "detected_value": detected_val,
                    "problematic_html": prob_html[:320],
                    "occurrences": occ,
                })

            for link in issue.get("affected_links") or []:
                link_key = (
                    link if isinstance(link, str)
                    else f"{link.get('url', '')}|{link.get('type', '')}"
                )
                if link_key and link_key not in seen_links:
                    seen_links.add(link_key)
                    entry.setdefault("affected_links", [])
                    if len(entry["affected_links"]) < 15:
                        entry["affected_links"].append(link)

    consolidated = [entry for entry, _, _ in groups.values()]
    consolidated.sort(
        key=lambda item: (
            SEVERITY_ORDER.get(item.get("severity", "Low"), 5),
            0 if item.get("scope") == "website" else 1,
            -(item.get("affected_pages_count") or 1),
            item.get("title", ""),
        )
    )
    return consolidated


def _check_sampled_assets_and_links(
    pages: list[dict],
    stop_event=None,
) -> tuple[dict[str, int | None], dict[str, int], dict[str, str], dict[str, int], dict[str, int | None]]:
    """Verify unique external links and images (status, retries, temp failures, redirects, byte size)."""
    max_ext = max(10, int(settings.MAX_ASSET_VERIFY_EXTERNAL_LINKS or 60))
    max_img = max(10, int(settings.MAX_ASSET_VERIFY_IMAGES or 80))

    unique_external = []
    seen_ext = set()
    unique_images = []
    seen_img = set()

    for page in pages:
        if (page.get("status_code") or 500) >= 400:
            continue
        for ext in page.get("external_links") or []:
            if ext not in seen_ext and len(unique_external) < max_ext:
                seen_ext.add(ext)
                unique_external.append(ext)
        for img in page.get("images") or []:
            src = (img.get("src") or "").strip() if isinstance(img, dict) else ""
            if src.startswith(("http://", "https://")) and src not in seen_img and len(unique_images) < max_img:
                seen_img.add(src)
                unique_images.append(src)

    external_statuses: dict[str, int | None] = {}
    external_redirects: dict[str, int] = {}
    external_temp_failures: dict[str, str] = {}
    image_sizes: dict[str, int] = {}
    image_statuses: dict[str, int | None] = {}

    if (not unique_external and not unique_images) or (stop_event and stop_event.is_set()):
        return external_statuses, external_redirects, external_temp_failures, image_sizes, image_statuses

    with create_http_client(timeout_seconds=6) as client:
        with ThreadPoolExecutor(max_workers=8) as pool:
            ext_futs = {pool.submit(check_url_status, u, client, 6): u for u in unique_external}
            img_futs = {pool.submit(check_url_status, u, client, 6): u for u in unique_images}

            for fut, url in ext_futs.items():
                if stop_event and stop_event.is_set():
                    break
                try:
                    res = fut.result()
                    external_statuses[url] = res.get("status_code")
                    if res.get("redirect_hops"):
                        external_redirects[url] = res["redirect_hops"]
                    if res.get("temporary_failure"):
                        st = res.get("status_code")
                        external_temp_failures[url] = (
                            f"Temporary HTTP {st}" if st else "Temporary timeout/network error"
                        )
                except Exception:
                    pass

            for fut, url in img_futs.items():
                if stop_event and stop_event.is_set():
                    break
                try:
                    res = fut.result()
                    if not res.get("temporary_failure"):
                        image_statuses[url] = res.get("status_code")
                    if res.get("content_length"):
                        image_sizes[url] = res["content_length"]
                except Exception:
                    pass

    return external_statuses, external_redirects, external_temp_failures, image_sizes, image_statuses


def run_seo_analysis(
    url: str,
    max_pages: int | None = None,
    max_depth: int | None = None,
    timeout_seconds: int | None = None,
    crawl_delay: float | None = None,
    concurrency: int | None = None,
    max_duration_seconds: int | None = None,
    respect_robots: bool | None = None,
    progress_callback=None,
    stop_event=None,
    competitors: list[str] | None = None,
    previous_offpage: dict | None = None,
    modules: list[str] | None = None,
):
    """Run complete crawling, On-Page SEO analysis, and Off-Page SEO analysis."""
    crawl_bundle = crawl_website(
        start_url=url,
        max_pages=max_pages,
        max_depth=max_depth,
        timeout_seconds=timeout_seconds,
        crawl_delay=crawl_delay,
        concurrency=concurrency,
        max_duration_seconds=max_duration_seconds,
        respect_robots=respect_robots,
        progress_callback=progress_callback,
        stop_event=stop_event,
        return_metadata=True,
    )

    pages = crawl_bundle["pages"]
    meta = crawl_bundle["meta"]

    if progress_callback:
        try:
            progress_callback({
                "status": "analyzing",
                "discovered_urls": meta["discovered_urls"],
                "crawled_urls": meta["crawled_urls"],
                "pending_urls": 0,
                "failed_urls": meta["failed_urls"],
                "progress_percent": 92,
                "current_url": "Running On-Page & Off-Page SEO analysis...",
            })
        except Exception:
            pass

    (
        external_status_map,
        external_redirect_map,
        external_temp_failures,
        image_sizes,
        image_statuses,
    ) = _check_sampled_assets_and_links(pages, stop_event=stop_event)

    # 1. Dedicated On-Page SEO module
    onpage_result = run_onpage_analysis(
        pages=pages,
        meta=meta,
        external_status_map=external_status_map,
        external_redirect_map=external_redirect_map,
        image_sizes=image_sizes,
        image_statuses=image_statuses,
        consolidate_fn=consolidate_issues,
        external_temp_failures=external_temp_failures,
    )

    # 1b. Technology stack detection (Wappalyzer-style)
    try:
        technologies = detect_technologies(pages)
    except Exception as err:  # never fail an audit because of detection
        technologies = {"technologies": [], "total": 0, "error": str(err)}

    # 2. Dedicated Off-Page SEO module
    offpage_result = run_offpage_analysis(
        website_url=meta.get("start_url") or url,
        pages=pages,
        external_status_map=external_status_map,
        competitors=competitors,
        previous_snapshot=previous_offpage,
    )

    # 3. The optimization modules (SEO, GEO, AEO, AIO, LLMO, SXO, Local, Technical, Entity, ASO, VSO, VEO, SMO, E-E-A-T)
    try:
        optimization_modules = run_optimization_modules(
            pages=pages, meta=meta, start_url=meta.get("start_url") or url, selected=modules,
        )
    except Exception as err:  # never fail an audit because of the module layer
        optimization_modules = {"selected": modules or [], "overall_score": None, "results": {}, "error": str(err)}

    onpage_issues = onpage_result["issues"]
    offpage_issues = consolidate_issues(offpage_result.get("issues") or [])
    offpage_result["issues"] = offpage_issues

    all_issues = consolidate_issues(onpage_issues + offpage_issues)

    overall_score = onpage_result["score"]
    category_scores = dict(onpage_result["category_scores"])
    if offpage_result.get("score") is not None:
        category_scores["off_page"] = offpage_result["score"]

    severity_counts = {
        "critical": sum(1 for i in all_issues if i["severity"] == "Critical"),
        "high": sum(1 for i in all_issues if i["severity"] == "High"),
        "medium": sum(1 for i in all_issues if i["severity"] == "Medium"),
        "low": sum(1 for i in all_issues if i["severity"] == "Low"),
        "info": sum(1 for i in all_issues if i["severity"] == "Info"),
    }

    group_counts = {
        "critical_errors": sum(1 for i in all_issues if i.get("issue_group") == "critical_error"),
        "warnings": sum(1 for i in all_issues if i.get("issue_group") == "warning"),
        "recommendations": sum(1 for i in all_issues if i.get("issue_group") == "recommendation"),
    }

    total_occurrences = sum(int(i.get("total_occurrences") or 1) for i in all_issues)

    recommended_improvements = [
        {
            "title": i["title"],
            "severity": i["severity"],
            "issue_group": i.get("issue_group", "recommendation"),
            "confidence": i.get("confidence", "Medium"),
            "category": i["category"],
            "pillar": i.get("pillar", "on_page"),
            "scope": i["scope"],
            "affected_count": i["affected_count"],
            "total_occurrences": i.get("total_occurrences", i["affected_count"]),
            "recommendation": i["suggested_fix"],
        }
        for i in all_issues[:10]
    ]

    summary = {
        "total_issues": len(all_issues),
        "total_occurrences": total_occurrences,
        "on_page_issues": len(onpage_issues),
        "off_page_issues": len(offpage_issues),
        "website_issues": sum(1 for i in all_issues if i.get("scope") == "website"),
        "page_issues": sum(1 for i in all_issues if i.get("scope") != "website"),
        "raw_occurrences": total_occurrences,
        **severity_counts,
        **group_counts,
        "internal_links": onpage_result["internal_links_count"],
        "external_links": onpage_result["external_links_count"],
        "avg_ttfb_ms": onpage_result["avg_ttfb_ms"],
        "median_ttfb_ms": onpage_result["median_ttfb_ms"],
        "robots_txt_found": meta["robots_txt_found"],
        "sitemap_found": meta["sitemap_found"],
    }

    crawl_stats = {
        "discovered_urls": meta["discovered_urls"],
        "crawled_urls": meta["crawled_urls"],
        "failed_urls": meta["failed_urls"],
        "pending_urls": meta["pending_urls"],
        "stopped_early": meta["stopped_early"],
        "duration_seconds": meta["duration_seconds"],
    }

    on_page_seo = {
        "score": onpage_result["score"],
        "grade": onpage_result["grade"],
        "category_scores": onpage_result["category_scores"],
        "cwv": onpage_result["cwv"],
        "severity_counts": onpage_result["severity_counts"],
        "issues_count": len(onpage_issues),
        "website_issues": onpage_result["website_issues"],
        "page_issues": onpage_result["page_issues"],
        "avg_ttfb_ms": onpage_result["avg_ttfb_ms"],
        "median_ttfb_ms": onpage_result["median_ttfb_ms"],
        "last_updated": onpage_result["last_updated"],
    }

    return {
        "score": overall_score,
        "grade": onpage_result["grade"],
        "category_scores": category_scores,
        "pages_scanned": len(pages),
        "crawl_stats": crawl_stats,
        "issues": all_issues,
        "page_analyses": onpage_result["page_analyses"],
        "recommended_improvements": recommended_improvements,
        "summary": summary,
        "on_page_seo": on_page_seo,
        "off_page_seo": offpage_result,
        "technologies": technologies,
        "optimization_modules": optimization_modules,
    }
