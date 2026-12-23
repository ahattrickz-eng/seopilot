"""Module: image_analyzer.
Complete Image SEO checks: missing alt, empty alt, duplicate alt text,
broken images, large/unoptimized images, missing dimensions, and WebP/AVIF opportunities.
"""

from collections import Counter
from urllib.parse import urlparse

from app.config.settings import settings

LEGACY_RASTER_EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".tiff")


def _is_tracking_pixel(image: dict) -> bool:
    src = (image.get("src") or "").strip().lower()
    if not src or src.startswith("data:image/svg+xml"):
        return True
    width = str(image.get("width") or "").strip()
    height = str(image.get("height") or "").strip()
    return width in ("0", "1") or height in ("0", "1")


def analyze_images(
    page,
    image_sizes: dict[str, int] | None = None,
    image_statuses: dict[str, int | None] | None = None,
):
    issues = []
    url = page.get("url", "")
    images = page.get("images") or []
    image_sizes = image_sizes or {}
    image_statuses = image_statuses or {}

    missing_alt = []
    empty_alt = []
    missing_dims = []
    legacy_format = []
    large_images = []
    broken_images = []
    alt_texts_by_src: dict[str, str] = {}
    raw_html_by_src: dict[str, str] = {}

    seen_missing = set()
    seen_empty = set()
    seen_dims = set()
    seen_legacy = set()
    seen_large = set()
    seen_broken = set()
    max_bytes = settings.MAX_IMAGE_SIZE_KB * 1024

    for image in images:
        if not isinstance(image, dict) or _is_tracking_pixel(image):
            continue

        src = (image.get("src") or "").strip()
        if src and image.get("raw_html") and src not in raw_html_by_src:
            raw_html_by_src[src] = image["raw_html"]
        alt_val = image.get("alt")

        # 1. Missing or empty alt
        if alt_val is None:
            if src not in seen_missing:
                seen_missing.add(src)
                missing_alt.append(src)
        elif isinstance(alt_val, str) and not alt_val.strip():
            if src not in seen_empty:
                seen_empty.add(src)
                empty_alt.append(src)
        elif isinstance(alt_val, str):
            alt_texts_by_src[src] = alt_val.strip().lower()

        # 2. Missing explicit width/height dimensions (CLS risk)
        if (not image.get("width") or not image.get("height")) and src not in seen_dims:
            seen_dims.add(src)
            missing_dims.append(src)

        # 3. Broken image status check
        img_status = image_statuses.get(src)
        if img_status is not None and img_status >= 400 and src not in seen_broken:
            seen_broken.add(src)
            broken_images.append((src, img_status))

        # 4. Large image check
        size_bytes = image_sizes.get(src)
        if size_bytes and size_bytes > max_bytes and src not in seen_large:
            seen_large.add(src)
            large_images.append((src, round(size_bytes / 1024)))

        # 5. Legacy format (WebP/AVIF opportunity)
        path_lower = (urlparse(src).path or "").lower()
        if any(path_lower.endswith(ext) for ext in LEGACY_RASTER_EXTS) and src not in seen_legacy:
            seen_legacy.add(src)
            legacy_format.append(src)

    # Duplicate alt text across >= 3 distinct images on the same page
    dup_alts = [
        (txt, cnt)
        for txt, cnt in Counter(alt_texts_by_src.values()).items()
        if cnt >= 3
    ]

    if broken_images:
        issues.append({
            "title": "Broken images detected",
            "category": "Image SEO",
            "scope": "page",
            "severity": "High",
            "confidence": "High",
            "occurrence_count": len(broken_images),
            "page_url": url,
            "current_value": f"{len(broken_images)} broken image(s)",
            "problematic_html": "\n".join(raw_html_by_src.get(s, f'<img src="{s}">') for s, _ in broken_images[:3]),
            "expected_value": "All <img> assets return HTTP 200 OK",
            "explanation": "Broken images fail to render for visitors and degrade page quality signals.",
            "description": f"{len(broken_images)} image(s) returned 4xx/5xx HTTP errors.",
            "suggested_fix": "Fix broken image URLs or restore missing image files on the server/CDN.",
            "affected_links": [{"url": src, "type": f"HTTP {st}"} for src, st in broken_images[:10]],
        })

    if missing_alt:
        issues.append({
            "title": "Missing image alt attributes",
            "category": "Image SEO",
            "scope": "page",
            "severity": "Medium",
            "confidence": "High",
            "occurrence_count": len(missing_alt),
            "page_url": url,
            "current_value": f"{len(missing_alt)} image(s) without an alt attribute",
            "problematic_html": "\n".join(raw_html_by_src.get(s, f'<img src="{s}">') for s in missing_alt[:3]),
            "expected_value": 'Descriptive alt="..." on informative images (or alt="" for decorative icons)',
            "explanation": "Images without alt attributes cannot be indexed for image search or read aloud by screen readers.",
            "description": f"{len(missing_alt)} image(s) have no alt attribute.",
            "suggested_fix": "Add descriptive alt text for informative images, or alt=\"\" for purely decorative graphics.",
            "affected_links": [{"url": src, "type": "image"} for src in missing_alt[:10]],
        })

    if large_images:
        largest_kb = max(kb for _, kb in large_images)
        issues.append({
            "title": "Large and unoptimized images",
            "category": "Image SEO",
            "scope": "page",
            "severity": "Medium",
            "confidence": "Medium",
            "occurrence_count": len(large_images),
            "page_url": url,
            "current_value": f"{len(large_images)} image(s) > {settings.MAX_IMAGE_SIZE_KB} KB (largest: {largest_kb} KB)",
            "problematic_html": "\n".join(raw_html_by_src.get(s, f'<img src="{s}">') for s, _ in large_images[:3]),
            "expected_value": f"Compressed images <= {settings.MAX_IMAGE_SIZE_KB} KB in WebP or AVIF format",
            "explanation": "Oversized image files increase page weight and slow down Largest Contentful Paint (LCP).",
            "description": f"{len(large_images)} image(s) exceed {settings.MAX_IMAGE_SIZE_KB} KB.",
            "suggested_fix": "Compress oversized images and serve responsive sizes in WebP or AVIF format.",
            "affected_links": [{"url": src, "type": f"{kb} KB"} for src, kb in large_images[:10]],
        })

    if missing_dims:
        issues.append({
            "title": "Missing image dimensions",
            "category": "Image SEO",
            "scope": "page",
            "severity": "Low",
            "confidence": "High",
            "occurrence_count": len(missing_dims),
            "page_url": url,
            "current_value": f"{len(missing_dims)} image(s) missing width/height attributes",
            "problematic_html": "\n".join(raw_html_by_src.get(s, f'<img src="{s}">') for s in missing_dims[:3]),
            "expected_value": 'Explicit width="..." height="..." attributes (or CSS aspect-ratio) on <img> tags',
            "explanation": "Images without explicit width and height attributes can cause layout shifts (CLS) as the page loads.",
            "description": f"{len(missing_dims)} image(s) omit explicit width or height attributes.",
            "suggested_fix": "Add explicit width and height attributes (or CSS aspect-ratio) to prevent Cumulative Layout Shift.",
            "affected_links": [{"url": src, "type": "image"} for src in missing_dims[:10]],
        })

    if dup_alts:
        sample = ", ".join(f'"{t}" ({c}x)' for t, c in dup_alts[:3])
        issues.append({
            "title": "Duplicate image alt text",
            "category": "Image SEO",
            "scope": "page",
            "severity": "Low",
            "page_url": url,
            "current_value": sample,
            "explanation": "Reusing identical alt text across multiple distinct images reduces descriptive accuracy for image search and accessibility.",
            "description": f"Repeated alt text found across distinct images ({sample}).",
            "suggested_fix": "Write unique, context-specific alt descriptions for each distinct visual.",
        })

    if empty_alt:
        issues.append({
            "title": "Empty image alt attributes",
            "category": "Image SEO",
            "scope": "page",
            "severity": "Info",
            "page_url": url,
            "current_value": f"{len(empty_alt)} image(s) with alt=\"\"",
            "explanation": "Empty alt=\"\" is valid for decorative icons, but any informative photo or product image with empty alt misses image SEO value.",
            "description": f"{len(empty_alt)} image(s) use empty alt attributes.",
            "suggested_fix": "Verify these images are purely decorative; add descriptive alt text to any informative visuals.",
            "affected_links": [{"url": src, "type": "image"} for src in empty_alt[:10]],
        })

    if len(legacy_format) >= 2:
        issues.append({
            "title": "WebP / AVIF image optimization opportunity",
            "category": "Image SEO",
            "scope": "page",
            "severity": "Info",
            "page_url": url,
            "current_value": f"{len(legacy_format)} JPEG/PNG image(s) could use WebP or AVIF",
            "explanation": "Modern formats like WebP and AVIF typically deliver 25–50% smaller file sizes than legacy JPEG/PNG files.",
            "description": f"{len(legacy_format)} legacy raster image(s) detected.",
            "suggested_fix": "Convert key photos and banners to WebP or AVIF with <picture> fallbacks where needed.",
            "affected_links": [{"url": src, "type": "legacy-format"} for src in legacy_format[:8]],
        })

    return issues
