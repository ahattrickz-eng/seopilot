"""Module: performance_analyzer.
Performance SEO checks using real HTTP timings, headers, and HTML resource signals:
TTFB, page load time, render-blocking CSS/JS, unoptimized payloads, caching,
compression, and measurable Core Web Vitals (LCP/FCP/CLS/INP) risk indicators.
"""


def analyze_performance_seo(page):
    issues = []

    url = page.get("url", "")
    ttfb_ms = page.get("ttfb_ms")
    load_time_ms = page.get("load_time_ms")
    html_size_bytes = page.get("html_size_bytes", 0)
    content_encoding = (page.get("content_encoding") or "").lower()
    cache_control = (page.get("cache_control") or "").strip()
    etag = (page.get("etag") or "").strip()

    blocking_scripts = page.get("render_blocking_scripts") or []
    blocking_styles = page.get("render_blocking_styles") or []
    dom_node_count = page.get("dom_node_count", 0)
    inline_style_bytes = page.get("inline_style_bytes", 0)
    inline_script_bytes = page.get("inline_script_bytes", 0)
    images = page.get("images") or []

    # 1. Server response time / TTFB (real measured HTTP timing)
    if ttfb_ms is not None and ttfb_ms > 800:
        sev = "High" if ttfb_ms > 1800 else "Medium"
        issues.append({
            "title": "Slow server response time (TTFB)",
            "category": "Performance SEO",
            "scope": "page",
            "severity": sev,
            "page_url": url,
            "current_value": f"TTFB: {ttfb_ms} ms (recommended < 800 ms)",
            "explanation": f"Time to First Byte measured {ttfb_ms} ms. Slow server response directly delays FCP and LCP.",
            "description": f"Server TTFB was {ttfb_ms} ms.",
            "suggested_fix": "Enable server-side page caching, optimize database queries, or place a CDN in front of the origin server.",
        })

    # 2. Total page load / transfer time (real measured HTTP response time)
    if load_time_ms is not None and load_time_ms > 2500:
        sev = "High" if load_time_ms > 4000 else "Medium"
        issues.append({
            "title": "Slow page loading time",
            "category": "Performance SEO",
            "scope": "page",
            "severity": sev,
            "page_url": url,
            "current_value": f"HTML fetch time: {load_time_ms} ms (recommended < 2500 ms)",
            "explanation": f"Downloading the HTML document took {load_time_ms} ms, indicating high latency or slow server rendering.",
            "description": f"Page response took {load_time_ms} ms.",
            "suggested_fix": "Reduce server processing time, enable HTTP/2 & compression, and cache static HTML responses.",
        })

    # 3. Render-blocking JavaScript & CSS in <head>
    if len(blocking_scripts) >= 1 or len(blocking_styles) >= 4:
        parts = []
        if blocking_scripts:
            parts.append(f"{len(blocking_scripts)} synchronous <script> in <head>")
        if len(blocking_styles) >= 4:
            parts.append(f"{len(blocking_styles)} blocking stylesheets")
        issues.append({
            "title": "Render-blocking CSS and JavaScript",
            "category": "Performance SEO",
            "scope": "page",
            "severity": "Medium" if len(blocking_scripts) >= 3 else "Low",
            "page_url": url,
            "current_value": ", ".join(parts),
            "explanation": "Synchronous scripts and numerous blocking stylesheets in <head> delay First Contentful Paint (FCP) and Largest Contentful Paint (LCP).",
            "description": f"Detected {', '.join(parts)}.",
            "suggested_fix": "Add defer or async to non-critical <script> tags, bundle stylesheets, and inline critical above-the-fold CSS.",
            "affected_links": [
                {"url": u, "type": "blocking-js"} for u in blocking_scripts[:5]
            ] + [
                {"url": u, "type": "blocking-css"} for u in blocking_styles[:5]
            ],
        })

    # 4. Measurable Core Web Vitals risk indicators (DOM size / INP & CLS risk)
    cwv_risks = []
    if dom_node_count > 1500:
        cwv_risks.append(f"excessive DOM size ({dom_node_count} nodes — INP/FCP risk)")
    unsized_imgs = sum(
        1 for img in images
        if isinstance(img, dict) and img.get("src") and (not img.get("width") or not img.get("height"))
    )
    if unsized_imgs >= 3:
        cwv_risks.append(f"{unsized_imgs} unsized images (CLS layout-shift risk)")

    if cwv_risks:
        issues.append({
            "title": "Core Web Vitals optimization indicators (LCP/FCP/CLS/INP)",
            "category": "Performance SEO",
            "scope": "page",
            "severity": "Low",
            "page_url": url,
            "current_value": "; ".join(cwv_risks),
            "explanation": "HTML structure signals indicate potential Core Web Vitals friction affecting CLS layout stability or INP/FCP responsiveness.",
            "description": "; ".join(cwv_risks),
            "suggested_fix": "Simplify deep DOM trees (< 1500 nodes), reserve image dimensions (width/height), and preload the hero LCP image.",
        })

    # 5. Unoptimized HTML / heavy inline resource payload
    unopt_notes = []
    if html_size_bytes > 200 * 1024:
        unopt_notes.append(f"HTML document is {round(html_size_bytes / 1024)} KB (> 200 KB)")
    if inline_style_bytes + inline_script_bytes > 50 * 1024:
        unopt_notes.append(
            f"{round((inline_style_bytes + inline_script_bytes) / 1024)} KB of inline CSS/JS"
        )

    if unopt_notes:
        issues.append({
            "title": "Unoptimized HTML and inline resources",
            "category": "Performance SEO",
            "scope": "page",
            "severity": "Low",
            "page_url": url,
            "current_value": "; ".join(unopt_notes),
            "explanation": "Bloated HTML documents and large inline CSS/JS blocks cannot be cached separately and increase parse time.",
            "description": "; ".join(unopt_notes),
            "suggested_fix": "Minify HTML, move large inline scripts/styles into cacheable external bundles, and remove unused markup.",
        })

    # 6. Compression opportunity (gzip / br)
    if html_size_bytes >= 10 * 1024 and not any(enc in content_encoding for enc in ("gzip", "br", "deflate", "zstd")):
        issues.append({
            "title": "HTTP compression opportunity (gzip / Brotli)",
            "category": "Performance SEO",
            "scope": "page",
            "severity": "Info",
            "page_url": url,
            "current_value": f"Content-Encoding: {content_encoding or 'none'} ({round(html_size_bytes / 1024)} KB)",
            "explanation": "Enabling gzip or Brotli compression reduces text/HTML transfer sizes by 60–80%.",
            "description": "Response did not advertise gzip or Brotli Content-Encoding.",
            "suggested_fix": "Enable gzip or Brotli compression in Nginx, Apache, or your CDN.",
        })

    # 7. Browser caching opportunity
    if not cache_control and not etag:
        issues.append({
            "title": "Caching header opportunity",
            "category": "Performance SEO",
            "scope": "page",
            "severity": "Info",
            "page_url": url,
            "current_value": "No Cache-Control or ETag header detected",
            "explanation": "Configuring Cache-Control and ETag headers allows repeat visitors and CDNs to validate or reuse responses faster.",
            "description": "Response lacks Cache-Control and ETag headers.",
            "suggested_fix": "Configure appropriate Cache-Control and ETag headers for HTML and static assets.",
        })

    return issues
