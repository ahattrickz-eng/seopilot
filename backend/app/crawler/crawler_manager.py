"""Module: crawler_manager.
Scalable, concurrent, robots.txt-aware website crawler supporting unlimited
(safe-scoped) or configurable page limits, sitemap/pagination discovery,
redirect/performance telemetry, live progress callbacks, and graceful cancellation.
"""

from collections import deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import re
import threading
import time
from urllib.parse import parse_qsl, urlencode, urldefrag, urljoin, urlparse, urlunparse
from urllib.robotparser import RobotFileParser
import xml.etree.ElementTree as ET

from app.config.settings import settings
from app.crawler.playwright_fetcher import fetch_page_with_playwright
from app.crawler.request_fetcher import create_http_client, fetch_page
from app.seo_analyzer.html_extractor import extract_html_data
from app.utils.logger import logger
from app.utils.security import is_safe_public_url

SKIPPED_EXTENSIONS = (
    ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".avif", ".ico",
    ".pdf", ".zip", ".rar", ".7z", ".tar", ".gz",
    ".mp4", ".webm", ".mp3", ".wav", ".ogg",
    ".css", ".js", ".mjs", ".json", ".xml", ".rss", ".atom",
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
)

SKIPPED_PATH_SEGMENTS = (
    "/wp-json/",
    "/wp-admin/",
    "/wp-login.php",
    "/xmlrpc.php",
    "/cdn-cgi/",
    "/feed/",
)

TRACKING_QUERY_PREFIXES = ("utm_",)
TRACKING_QUERY_KEYS = {
    "fbclid", "gclid", "msclkid", "mc_cid", "mc_eid",
    "ref", "share", "rdid", "share_url", "replytocom", "sessionid", "phpsessid",
}


def normalize_url(url: str) -> str:
    """Normalize scheme, host casing, fragments, tracking params, index files, and trailing slash."""
    clean, _ = urldefrag((url or "").strip())
    parsed = urlparse(clean)

    scheme = (parsed.scheme or "https").lower()
    netloc = (parsed.netloc or "").lower()
    path = (parsed.path or "").rstrip("/")

    if path.lower().endswith(("/index.html", "/index.htm", "/index.php", "/default.aspx")):
        path = re.sub(r"/(?:index\.html?|index\.php|default\.aspx)$", "", path, flags=re.I)

    filtered_params = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in TRACKING_QUERY_KEYS
        and not any(k.lower().startswith(p) for p in TRACKING_QUERY_PREFIXES)
    ]
    filtered_params.sort()
    query = urlencode(filtered_params)

    normalized = urlunparse((scheme, netloc, path, "", query, ""))
    return normalized.rstrip("/")


def is_crawlable_page_url(url: str) -> bool:
    """Return True if URL looks like an HTML page rather than a static binary asset."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False

    path_lower = (parsed.path or "").lower()
    if any(path_lower.endswith(ext) for ext in SKIPPED_EXTENSIONS):
        return False

    if any(seg in path_lower for seg in SKIPPED_PATH_SEGMENTS) or path_lower.endswith("/feed"):
        return False

    return True


def _canonical_domain(hostname: str | None) -> str:
    host = (hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _looks_like_js_shell(page_data: dict) -> bool:
    word_count = page_data.get("word_count", 0)
    html = (page_data.get("html") or "").lower()
    h1_list = (page_data.get("headings") or {}).get("h1") or []

    if word_count >= 40 or h1_list:
        return False

    spa_markers = (
        'id="root"',
        "id='root'",
        'id="app"',
        "id='app'",
        'id="__next"',
        "enable javascript",
        "__nuxt",
    )
    return any(marker in html for marker in spa_markers)


def _fetch_robots_and_sitemaps(start_url: str, client) -> dict:
    """Inspect and validate robots.txt and XML sitemap(s)."""
    parsed = urlparse(start_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    robots_url = f"{origin}/robots.txt"
    default_sitemap_url = f"{origin}/sitemap.xml"

    rp = RobotFileParser()
    robots_found = False
    robots_invalid = False
    robots_error = ""
    robots_crawl_delay = None
    sitemap_candidates = []

    try:
        resp = client.get(robots_url, timeout=8)
        if resp.status_code == 200:
            body = (resp.text or "").strip()
            if not body:
                robots_invalid = True
                robots_error = "robots.txt returned HTTP 200 but is empty"
            elif "<html" in body[:400].lower() or "<!doctype html" in body[:400].lower():
                robots_invalid = True
                robots_error = "robots.txt returned an HTML page instead of plain text directives"
            else:
                lines = body.splitlines()
                has_directive = any(
                    re.match(r"^\s*(user-agent|allow|disallow|sitemap|crawl-delay)\s*:", ln, flags=re.I)
                    for ln in lines
                )
                if not has_directive:
                    robots_invalid = True
                    robots_error = "robots.txt does not contain valid User-agent/Disallow/Allow directives"
                else:
                    robots_found = True
                    rp.parse(lines)
                    try:
                        delay = rp.crawl_delay(settings.USER_AGENT) or rp.crawl_delay("*")
                        if delay is not None:
                            robots_crawl_delay = min(float(delay), 5.0)
                    except Exception:
                        pass
                    for line in lines:
                        m = re.match(r"^\s*sitemap\s*:\s*(\S+)", line, flags=re.I)
                        if m:
                            sitemap_candidates.append(m.group(1).strip())
    except Exception as err:
        logger.debug("robots.txt fetch skipped for %s: %s", origin, err)

    if not sitemap_candidates:
        sitemap_candidates.append(default_sitemap_url)

    sitemap_found = False
    sitemap_invalid = False
    sitemap_error = ""
    sitemap_urls = []
    base_domain = _canonical_domain(parsed.hostname)
    seen_sitemaps = set()

    def _parse_sitemap(sm_url: str, depth: int = 0):
        nonlocal sitemap_found, sitemap_invalid, sitemap_error
        if depth > 4 or sm_url in seen_sitemaps:
            return
        seen_sitemaps.add(sm_url)
        try:
            sm_resp = client.get(sm_url, timeout=10)
            if sm_resp.status_code != 200:
                return
            text = (sm_resp.text or "").strip()
            if not text:
                sitemap_invalid = True
                sitemap_error = "sitemap.xml returned HTTP 200 but is empty"
                return
            if "<html" in text[:400].lower() or "<!doctype html" in text[:400].lower():
                sitemap_invalid = True
                sitemap_error = "sitemap.xml returned an HTML page instead of valid XML"
                return
            try:
                root = ET.fromstring(text.encode("utf-8", errors="ignore"))
            except ET.ParseError as parse_err:
                sitemap_invalid = True
                sitemap_error = f"Malformed sitemap XML: {parse_err}"
                return

            tag_lower = root.tag.lower()
            if not (tag_lower.endswith("urlset") or tag_lower.endswith("sitemapindex")):
                sitemap_invalid = True
                sitemap_error = f"Unexpected sitemap root element <{root.tag}>"
                return

            sitemap_found = True
            if tag_lower.endswith("sitemapindex"):
                for loc in root.iter():
                    if loc.tag.lower().endswith("loc") and loc.text:
                        _parse_sitemap(loc.text.strip(), depth + 1)
            else:
                for loc in root.iter():
                    if loc.tag.lower().endswith("loc") and loc.text:
                        candidate = normalize_url(loc.text.strip())
                        if (
                            is_crawlable_page_url(candidate)
                            and _canonical_domain(urlparse(candidate).hostname) == base_domain
                        ):
                            sitemap_urls.append(candidate)
        except Exception as err:
            logger.debug("Sitemap parse error for %s: %s", sm_url, err)

    for sm in sitemap_candidates[:20]:
        _parse_sitemap(sm)

    return {
        "robots_parser": rp if robots_found else None,
        "robots_txt_found": robots_found,
        "robots_txt_invalid": robots_invalid,
        "robots_txt_error": robots_error,
        "robots_txt_url": robots_url,
        "robots_crawl_delay": robots_crawl_delay,
        "sitemap_found": sitemap_found,
        "sitemap_invalid": sitemap_invalid,
        "sitemap_error": sitemap_error,
        "sitemap_url": sitemap_candidates[0] if sitemap_candidates else default_sitemap_url,
        "sitemap_urls": list(dict.fromkeys(sitemap_urls)),
    }


def crawl_website(
    start_url: str,
    max_pages: int | None = None,
    max_depth: int | None = None,
    timeout_seconds: int | None = None,
    crawl_delay: float | None = None,
    concurrency: int | None = None,
    max_duration_seconds: int | None = None,
    respect_robots: bool | None = None,
    progress_callback=None,
    stop_event: threading.Event | None = None,
    return_metadata: bool = False,
):
    if not is_safe_public_url(start_url):
        raise ValueError("Website URL is not a safe public URL")

    configured_max = settings.MAX_CRAWL_PAGES if max_pages is None else max_pages
    safety_cap = int(settings.MAX_CRAWL_SAFETY_LIMIT or 0)
    if configured_max is None or int(configured_max) <= 0:
        # 0 safety_cap means truly unlimited: crawl every reachable internal page
        effective_max_pages = safety_cap if safety_cap > 0 else None
    else:
        effective_max_pages = (
            min(int(configured_max), safety_cap) if safety_cap > 0 else int(configured_max)
        )

    effective_max_depth = max_depth if max_depth is not None else settings.MAX_CRAWL_DEPTH
    effective_timeout = timeout_seconds or settings.CRAWL_TIMEOUT_SECONDS
    effective_concurrency = max(1, min(int(concurrency or settings.CRAWL_CONCURRENCY), 10))
    raw_duration = (
        max_duration_seconds
        if max_duration_seconds is not None
        else settings.MAX_CRAWL_DURATION_SECONDS
    )
    effective_max_duration = int(raw_duration) if raw_duration and int(raw_duration) > 0 else None
    effective_respect_robots = (
        settings.RESPECT_ROBOTS_TXT if respect_robots is None else respect_robots
    )

    start_time = time.monotonic()
    start_url_norm = normalize_url(start_url)
    base_domain = _canonical_domain(urlparse(start_url_norm).hostname)

    rate_lock = threading.Lock()
    last_request_ts = [0.0]

    with create_http_client(effective_timeout) as client:
        robots_info = _fetch_robots_and_sitemaps(start_url_norm, client)
        rp = robots_info["robots_parser"] if effective_respect_robots else None

        effective_delay = (
            crawl_delay if crawl_delay is not None else settings.CRAWL_DELAY_SECONDS
        )
        if robots_info["robots_crawl_delay"] is not None:
            effective_delay = max(effective_delay, robots_info["robots_crawl_delay"])

        discovered = {start_url_norm}
        visited = set()
        failed_urls = set()
        queue = deque([(start_url_norm, 0)])
        queued_set = {start_url_norm}
        inbound_links: dict[str, set[str]] = {start_url_norm: set()}
        raw_to_normalized: dict[str, set[str]] = {}
        redirecting_urls: dict[str, list[dict]] = {}
        pages = []
        stopped_early = False

        for sm_url in robots_info["sitemap_urls"]:
            if sm_url not in discovered and (
                effective_max_pages is None or len(discovered) < effective_max_pages * 2
            ):
                discovered.add(sm_url)
                queued_set.add(sm_url)
                queue.append((sm_url, 1))
                inbound_links.setdefault(sm_url, set())

        def _emit_progress(current_url: str = "", force_status: str = "running"):
            if not progress_callback:
                return
            crawled_count = len(pages)
            failed_count = len(failed_urls)
            discovered_count = len(discovered)
            pending_count = len(queue) + len(in_flight)
            if effective_max_pages is None:
                denom = discovered_count if discovered_count else 1
            else:
                denom = min(discovered_count, effective_max_pages) if discovered_count else 1
            pct = min(
                99 if force_status == "running" else 100,
                int((crawled_count / max(1, denom)) * 100),
            )
            try:
                progress_callback({
                    "status": force_status,
                    "discovered_urls": discovered_count,
                    "crawled_urls": crawled_count,
                    "pending_urls": pending_count,
                    "failed_urls": failed_count,
                    "progress_percent": pct,
                    "current_url": current_url,
                    "max_pages": 0 if effective_max_pages is None else effective_max_pages,
                })
            except Exception:
                pass

        def _fetch_single(target_url: str, depth: int):
            if stop_event and stop_event.is_set():
                return None

            if effective_delay > 0:
                with rate_lock:
                    now = time.monotonic()
                    wait_for = effective_delay - (now - last_request_ts[0])
                    if wait_for > 0:
                        time.sleep(wait_for)
                    last_request_ts[0] = time.monotonic()

            if not is_safe_public_url(target_url):
                return {"skip": True, "url": target_url}

            if rp is not None:
                try:
                    if not rp.can_fetch(settings.USER_AGENT, target_url):
                        return {"skip": True, "url": target_url, "blocked_by_robots": True}
                except Exception:
                    pass

            result = fetch_page(target_url, client=client, timeout_seconds=effective_timeout)
            status_code = result.get("status_code")

            if not result.get("redirect_loop") and (status_code is None or status_code in (403, 429)):
                pw_result = fetch_page_with_playwright(target_url)
                if pw_result.get("status_code") is not None:
                    result = {
                        **result,
                        **pw_result,
                        "requested_url": target_url,
                        "redirect_loop": False,
                    }
                    status_code = result.get("status_code")

            if status_code is None:
                return {
                    "url": target_url,
                    "requested_url": target_url,
                    "status_code": None,
                    "depth": depth,
                    "redirect_chain": result.get("redirect_chain", []),
                    "redirect_loop": result.get("redirect_loop", False),
                    "ttfb_ms": result.get("ttfb_ms"),
                    "load_time_ms": result.get("load_time_ms"),
                    "error": result.get("error", "Unable to fetch page"),
                }

            final_url = normalize_url(result.get("url") or target_url)
            content_type = (result.get("content_type") or "").lower()
            if content_type and "text/html" not in content_type and "application/xhtml" not in content_type:
                return {"skip": True, "url": target_url}

            html = result.get("html", "")
            page_data = extract_html_data(final_url, html, status_code)

            if status_code < 400 and _looks_like_js_shell(page_data):
                pw_result = fetch_page_with_playwright(final_url)
                if pw_result.get("status_code") is not None and pw_result.get("html"):
                    pw_page = extract_html_data(
                        normalize_url(pw_result.get("url") or final_url),
                        pw_result["html"],
                        pw_result["status_code"],
                    )
                    if pw_page.get("word_count", 0) > page_data.get("word_count", 0):
                        page_data = pw_page

            page_data["requested_url"] = target_url
            page_data["depth"] = depth
            page_data["redirect_chain"] = result.get("redirect_chain", [])
            page_data["redirect_loop"] = result.get("redirect_loop", False)
            page_data["ttfb_ms"] = result.get("ttfb_ms")
            page_data["ttfb_samples_ms"] = result.get("ttfb_samples_ms") or []
            page_data["load_time_ms"] = result.get("load_time_ms")
            page_data["html_size_bytes"] = result.get("html_size_bytes", len(html.encode("utf-8", errors="ignore")))
            page_data["content_encoding"] = result.get("content_encoding", "")
            page_data["cache_control"] = result.get("cache_control", "")
            page_data["etag"] = result.get("etag", "")
            page_data["http_canonical"] = result.get("http_canonical", "")
            page_data["response_headers"] = result.get("response_headers") or {}
            page_data["cookie_names"] = result.get("cookie_names") or []
            return page_data

        in_flight = {}
        _emit_progress(start_url_norm, "running")

        with ThreadPoolExecutor(max_workers=effective_concurrency) as executor:
            while (queue or in_flight) and (
                effective_max_pages is None or len(pages) < effective_max_pages
            ):
                if stop_event and stop_event.is_set():
                    stopped_early = True
                    break

                if effective_max_duration is not None and (
                    time.monotonic() - start_time >= effective_max_duration
                ):
                    stopped_early = True
                    break

                while (
                    queue
                    and len(in_flight) < effective_concurrency
                    and (
                        effective_max_pages is None
                        or len(pages) + len(in_flight) < effective_max_pages
                    )
                ):
                    next_url, depth = queue.popleft()
                    if next_url in visited:
                        continue
                    visited.add(next_url)
                    fut = executor.submit(_fetch_single, next_url, depth)
                    in_flight[fut] = (next_url, depth)

                if not in_flight:
                    break

                done, _ = wait(in_flight.keys(), timeout=0.5, return_when=FIRST_COMPLETED)
                for fut in done:
                    req_url, depth = in_flight.pop(fut)
                    try:
                        page_data = fut.result()
                    except Exception as err:
                        logger.warning("Worker error crawling %s: %s", req_url, err)
                        failed_urls.add(req_url)
                        pages.append({
                            "url": req_url,
                            "requested_url": req_url,
                            "status_code": None,
                            "depth": depth,
                            "error": str(err),
                        })
                        _emit_progress(req_url, "running")
                        continue

                    if not page_data or page_data.get("skip"):
                        _emit_progress(req_url, "running")
                        continue

                    chain = page_data.get("redirect_chain") or []
                    if chain:
                        redirecting_urls[req_url] = chain

                    final_url = page_data.get("url") or req_url
                    if final_url != req_url:
                        raw_to_normalized.setdefault(final_url, set()).add(req_url)
                        if final_url in visited:
                            _emit_progress(final_url, "running")
                            continue
                        visited.add(final_url)

                    if page_data.get("status_code") is None or (page_data.get("status_code") or 0) >= 400:
                        failed_urls.add(final_url)

                    pages.append(page_data)

                    if depth < effective_max_depth and (page_data.get("status_code") or 500) < 400:
                        link_pool = list(page_data.get("internal_links") or [])
                        pagination = page_data.get("pagination") or {}
                        for p_key in ("next", "prev"):
                            if pagination.get(p_key):
                                link_pool.append(pagination[p_key])

                        candidates = []
                        for raw_link in link_pool:
                            abs_raw = urljoin(final_url, raw_link)
                            abs_norm = normalize_url(abs_raw)

                            if not is_crawlable_page_url(abs_norm):
                                continue
                            if _canonical_domain(urlparse(abs_norm).hostname) != base_domain:
                                continue

                            clean_raw, _ = urldefrag(abs_raw)
                            raw_to_normalized.setdefault(abs_norm, set()).add(clean_raw)

                            if abs_norm != final_url:
                                inbound_links.setdefault(abs_norm, set()).add(final_url)

                            if abs_norm not in discovered:
                                discovered.add(abs_norm)

                            if abs_norm not in visited and abs_norm not in queued_set:
                                candidates.append(abs_norm)

                        candidates.sort(
                            key=lambda u: (
                                bool(urlparse(u).query),
                                urlparse(u).path.count("/"),
                                len(u),
                            )
                        )
                        for cand in candidates:
                            if (
                                effective_max_pages is not None
                                and len(visited) + len(queue) >= effective_max_pages * 3
                            ):
                                break
                            queued_set.add(cand)
                            queue.append((cand, depth + 1))

                    _emit_progress(final_url, "running")

            for fut in in_flight:
                fut.cancel()

    duration_seconds = round(time.monotonic() - start_time, 2)
    duplicate_url_groups = {
        norm: sorted(variants)
        for norm, variants in raw_to_normalized.items()
        if len(variants) > 1
    }

    if return_metadata:
        return {
            "pages": pages,
            "meta": {
                "start_url": start_url_norm,
                "discovered_urls": len(discovered),
                "crawled_urls": len(pages),
                "failed_urls": len(failed_urls),
                "pending_urls": len(queue),
                "stopped_early": stopped_early,
                "duration_seconds": duration_seconds,
                "robots_txt_found": robots_info["robots_txt_found"],
                "robots_txt_invalid": robots_info["robots_txt_invalid"],
                "robots_txt_error": robots_info["robots_txt_error"],
                "robots_txt_url": robots_info["robots_txt_url"],
                "sitemap_found": robots_info["sitemap_found"],
                "sitemap_invalid": robots_info["sitemap_invalid"],
                "sitemap_error": robots_info["sitemap_error"],
                "sitemap_url": robots_info["sitemap_url"],
                "sitemap_urls": robots_info["sitemap_urls"],
                "inbound_links": {k: list(v) for k, v in inbound_links.items()},
                "duplicate_url_groups": duplicate_url_groups,
                "redirecting_urls": redirecting_urls,
            },
        }

    return pages
