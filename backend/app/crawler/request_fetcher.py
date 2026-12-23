"""Module: request_fetcher.
Fast HTTP page fetcher with connection pooling, median streaming TTFB rechecks,
caching/compression header inspection, redirect chain/loop tracking,
and retry-aware link/image HTTP verification distinguishing broken vs temporary failures.
"""

import re
import statistics
import time
import httpx

from app.config.settings import settings

DEFAULT_HEADERS = {
    "User-Agent": (
        f"{settings.USER_AGENT} "
        "(compatible; Mozilla/5.0; +https://seopilot.local)"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
}

TRANSIENT_HTTP_STATUSES = {408, 425, 502, 503, 504}
BOT_PROTECTED_STATUSES = {401, 403, 429, 999}


def create_http_client(timeout_seconds: int | None = None) -> httpx.Client:
    """Create a reusable HTTP client for a crawl session."""
    timeout = timeout_seconds or settings.CRAWL_TIMEOUT_SECONDS
    return httpx.Client(
        timeout=timeout,
        follow_redirects=True,
        max_redirects=10,
        headers=DEFAULT_HEADERS,
        limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
    )


def _measure_median_ttfb(
    active_client: httpx.Client,
    final_url: str,
    first_ttfb_ms: int,
    status_code: int,
) -> tuple[int, list[int]]:
    """
    Recheck TTFB on slow initial responses (> 450 ms) using 2 lightweight probes on the
    warm keep-alive connection and return the median TTFB to eliminate cold-TLS spikes.
    """
    samples = [first_ttfb_ms]
    if status_code >= 400 or first_ttfb_ms <= 450:
        return first_ttfb_ms, samples

    for _ in range(2):
        try:
            t_probe = time.perf_counter()
            with active_client.stream("HEAD", final_url, timeout=6) as probe_resp:
                probe_ms = round((time.perf_counter() - t_probe) * 1000)
                if probe_resp.status_code < 400:
                    samples.append(probe_ms)
                else:
                    # Fallback lightweight GET headers-only stream when HEAD is disallowed
                    t_g = time.perf_counter()
                    with active_client.stream("GET", final_url, timeout=6):
                        samples.append(round((time.perf_counter() - t_g) * 1000))
        except Exception:
            break

    median_ms = round(statistics.median(samples))
    return median_ms, samples


def fetch_page(
    url: str,
    client: httpx.Client | None = None,
    timeout_seconds: int | None = None,
):
    """Fetch a URL and capture median streaming TTFB, load time, headers, redirect chain, and HTML."""
    own_client = client is None
    active_client = create_http_client(timeout_seconds) if own_client else client

    last_error = ""
    redirect_loop = False

    try:
        for attempt in range(2):
            try:
                t0 = time.perf_counter()
                with active_client.stream("GET", url) as response:
                    # True Time to First Byte: measured when response status + headers arrive
                    first_ttfb_ms = round((time.perf_counter() - t0) * 1000)
                    raw_bytes = response.read() or b""
                    total_ms = round((time.perf_counter() - t0) * 1000)

                    redirect_chain = [
                        {
                            "url": str(hop.url),
                            "status_code": hop.status_code,
                        }
                        for hop in response.history
                    ]

                    http_canonical = ""
                    link_hdr = response.headers.get("link", "")
                    if link_hdr and "canonical" in link_hdr.lower():
                        m = re.search(
                            r"<([^>]+)>\s*;\s*[^,]*rel\s*=\s*[\"']?canonical[\"']?",
                            link_hdr,
                            flags=re.I,
                        )
                        if m:
                            http_canonical = m.group(1).strip()

                    final_url_str = str(response.url)
                    status_code = response.status_code
                    html_text = response.text
                    content_type = response.headers.get("content-type", "")
                    content_encoding = response.headers.get("content-encoding", "")
                    cache_control = response.headers.get("cache-control", "")
                    etag = response.headers.get("etag", "")
                    # Kept for technology detection: header values (trimmed) and
                    # cookie NAMES only - cookie values are never stored.
                    response_headers = {
                        k.lower(): str(v)[:300]
                        for k, v in response.headers.items()
                        if k.lower() != "set-cookie"
                    }
                    cookie_names = sorted({
                        c.split("=", 1)[0].strip()
                        for c in response.headers.get_list("set-cookie")
                        if "=" in c
                    })

                # Recheck TTFB outside the first stream context if initial measurement spiked
                median_ttfb_ms, ttfb_samples = _measure_median_ttfb(
                    active_client, final_url_str, first_ttfb_ms, status_code
                )

                return {
                    "url": final_url_str,
                    "requested_url": url,
                    "status_code": status_code,
                    "html": html_text,
                    "content_type": content_type,
                    "content_encoding": content_encoding,
                    "cache_control": cache_control,
                    "etag": etag,
                    "response_headers": response_headers,
                    "cookie_names": cookie_names,
                    "http_canonical": http_canonical,
                    "html_size_bytes": len(raw_bytes),
                    "ttfb_ms": median_ttfb_ms,
                    "ttfb_samples_ms": ttfb_samples,
                    "load_time_ms": total_ms,
                    "redirect_chain": redirect_chain,
                    "redirect_loop": False,
                }
            except httpx.TooManyRedirects as error:
                redirect_loop = True
                last_error = f"Redirect loop or excessive redirects: {error}"
                break
            except (httpx.TimeoutException, httpx.ConnectError) as error:
                last_error = str(error)
                if attempt == 0:
                    time.sleep(0.35)
                    continue
            except httpx.HTTPError as error:
                last_error = str(error)
                break

        return {
            "url": url,
            "requested_url": url,
            "status_code": None,
            "html": "",
            "content_type": "",
            "content_encoding": "",
            "cache_control": "",
            "etag": "",
            "http_canonical": "",
            "html_size_bytes": 0,
            "ttfb_ms": None,
            "ttfb_samples_ms": [],
            "load_time_ms": None,
            "redirect_chain": [],
            "redirect_loop": redirect_loop,
            "error": last_error or "HTTP request failed",
        }
    finally:
        if own_client:
            active_client.close()


def check_url_status(url: str, client: httpx.Client | None = None, timeout: int = 8) -> dict:
    """
    Validate a link or image via HTTP HEAD (fallback GET) with automatic retry on transient
    failures (timeouts, connection resets, 408/502/503/504).
    Classifies result cleanly into status_category: 'ok' | 'broken' | 'bot_protected' | 'temporary_failure'.
    """
    own_client = client is None
    active_client = create_http_client(timeout) if own_client else client

    last_err = ""
    last_status = None
    last_hops = 0

    try:
        for attempt in range(2):
            try:
                try:
                    resp = active_client.head(url, timeout=timeout)
                    if resp.status_code in (405, 501, 403, 400):
                        resp = active_client.get(url, timeout=timeout)
                except httpx.HTTPError:
                    resp = active_client.get(url, timeout=timeout)

                last_status = resp.status_code
                last_hops = len(resp.history)

                if resp.status_code in TRANSIENT_HTTP_STATUSES and attempt == 0:
                    time.sleep(0.4)
                    continue

                content_length_raw = resp.headers.get("content-length")
                content_length = (
                    int(content_length_raw)
                    if content_length_raw and content_length_raw.isdigit()
                    else (len(resp.content) if resp.request.method == "GET" else None)
                )

                if resp.status_code < 400:
                    category = "ok"
                elif resp.status_code in BOT_PROTECTED_STATUSES:
                    category = "bot_protected"
                elif resp.status_code in TRANSIENT_HTTP_STATUSES:
                    category = "temporary_failure"
                else:
                    category = "broken"

                return {
                    "url": url,
                    "status_code": resp.status_code,
                    "status_category": category,
                    "temporary_failure": category == "temporary_failure",
                    "content_length": content_length,
                    "content_type": resp.headers.get("content-type", ""),
                    "redirect_hops": last_hops,
                }
            except httpx.TooManyRedirects:
                return {
                    "url": url,
                    "status_code": 310,
                    "status_category": "broken",
                    "temporary_failure": False,
                    "content_length": None,
                    "content_type": "",
                    "redirect_hops": 10,
                    "error": "Redirect loop",
                }
            except (httpx.TimeoutException, httpx.ConnectError, httpx.RemoteProtocolError) as err:
                last_err = str(err)
                if attempt == 0:
                    time.sleep(0.4)
                    continue
            except Exception as err:
                last_err = str(err)
                break

        return {
            "url": url,
            "status_code": last_status,
            "status_category": "temporary_failure",
            "temporary_failure": True,
            "content_length": None,
            "content_type": "",
            "redirect_hops": last_hops,
            "error": last_err or "Temporary network timeout/connection error",
        }
    finally:
        if own_client:
            active_client.close()
