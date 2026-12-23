"""Module: html_extractor.
Complete HTML extraction for On-Page, Technical, Image, Link, Advanced,
Mobile, and Performance SEO analysis.
"""

import json
import re
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup, NavigableString, Tag

from app.seo_analyzer.text_metrics import count_words


def clean_text(value):
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())


def _canonical_domain(hostname: str | None) -> str:
    host = (hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _has_rel(tag: Tag, target: str) -> bool:
    rel = tag.get("rel")
    if isinstance(rel, str):
        return rel.strip().lower() == target
    if isinstance(rel, list):
        return any(isinstance(r, str) and r.strip().lower() == target for r in rel)
    return False


def extract_element_text(element, include_root_hidden=False):
    if not isinstance(element, Tag):
        return ""
    parts = []

    def walk(node, is_root=False):
        if isinstance(node, NavigableString):
            parts.append(str(node))
            return
        if not isinstance(node, Tag):
            return
        if node.name in ("script", "style", "noscript"):
            return
        if (
            str(node.get("aria-hidden", "")).lower() == "true"
            and not (is_root and include_root_hidden)
        ):
            return
        for child in node.children:
            walk(child)

    walk(element, True)
    return clean_text(" ".join(parts))


def get_referenced_text(element, soup):
    ids = str(element.get("aria-labelledby", "")).split()
    if not ids:
        return ""
    parts = []
    for element_id in ids:
        referenced = soup.find(id=element_id)
        if referenced:
            text = extract_element_text(referenced, include_root_hidden=True)
            if text:
                parts.append(text)
    return clean_text(" ".join(parts))


def get_accessible_link_text(link, soup):
    labelled_text = get_referenced_text(link, soup)
    if labelled_text:
        return labelled_text, "aria-labelledby"

    aria_label = clean_text(link.get("aria-label", ""))
    if aria_label:
        return aria_label, "aria-label"

    anchor_text = extract_element_text(link)
    if anchor_text:
        return anchor_text, "link text"

    for image in link.find_all("img"):
        image_alt = clean_text(image.get("alt", ""))
        if image_alt:
            return image_alt, "image alt"

    for svg in link.find_all("svg"):
        svg_labelled = get_referenced_text(svg, soup)
        if svg_labelled:
            return svg_labelled, "SVG aria-labelledby"
        svg_label = clean_text(svg.get("aria-label", ""))
        if svg_label:
            return svg_label, "SVG aria-label"
        svg_title = svg.find("title")
        if svg_title:
            title_text = extract_element_text(svg_title)
            if title_text:
                return title_text, "SVG title"

    for child in link.find_all(["span", "i", "button"]):
        child_label = clean_text(child.get("aria-label", "") or child.get("title", ""))
        if child_label:
            return child_label, "child label"

    for input_element in link.find_all("input"):
        input_type = str(input_element.get("type", "")).lower()
        if input_type == "image":
            image_alt = clean_text(input_element.get("alt", ""))
            if image_alt:
                return image_alt, "input image alt"
        if input_type in ("button", "submit", "reset"):
            value = clean_text(input_element.get("value", ""))
            if value:
                return value, "input value"

    title = clean_text(link.get("title", ""))
    if title:
        return title, "title attribute"

    return "", "none"


def extract_html_data(url: str, html: str, status_code: int):
    soup = BeautifulSoup(html, "lxml")
    head = soup.head or soup
    parsed_page = urlparse(url)
    base_domain = _canonical_domain(parsed_page.hostname)
    is_https = parsed_page.scheme.lower() == "https"

    # DOM complexity (before stripping scripts/styles)
    dom_node_count = len(soup.find_all(True))

    # 1. HTML language
    html_tag = soup.find("html")
    html_lang = clean_text(html_tag.get("lang", "")) if html_tag else ""

    # 2. Title (track duplicates & raw HTML snippet)
    all_title_tags = head.find_all("title") or soup.find_all("title")
    title_count = len(all_title_tags)
    title_tag = all_title_tags[0] if all_title_tags else None
    title = clean_text(title_tag.get_text(" ", strip=True)) if title_tag else ""
    title_html = str(title_tag).strip()[:300] if title_tag else ""

    # 3. Meta description in <head> (track duplicates & raw HTML snippet)
    all_meta_desc_tags = head.find_all(
        "meta",
        attrs={"name": lambda v: isinstance(v, str) and v.strip().lower() == "description"},
    )
    meta_description_count = len(all_meta_desc_tags)
    meta_desc_tag = all_meta_desc_tags[0] if all_meta_desc_tags else None
    meta_description_present = meta_desc_tag is not None
    description = clean_text(meta_desc_tag.get("content", "")) if meta_desc_tag else ""
    meta_description_html = "\n".join(str(t).strip()[:300] for t in all_meta_desc_tags[:3])

    # 4. Canonical in <head> (detect multiple conflicting canonicals & raw HTML)
    canonical_tags = head.find_all(
        lambda t: isinstance(t, Tag) and t.name == "link" and _has_rel(t, "canonical")
    )
    canonical_urls = [
        urljoin(url, clean_text(ct.get("href", "")))
        for ct in canonical_tags
        if clean_text(ct.get("href", ""))
    ]
    canonical_count = len(canonical_tags)
    canonical_tag = canonical_tags[0] if canonical_tags else None
    canonical_raw = clean_text(canonical_tag.get("href", "")) if canonical_tag else ""
    canonical = urljoin(url, canonical_raw) if canonical_raw else ""
    canonical_html = "\n".join(str(t).strip()[:300] for t in canonical_tags[:3])

    # 5. Viewport & Robots directives
    viewport_tag = head.find(
        "meta",
        attrs={"name": lambda v: isinstance(v, str) and v.strip().lower() == "viewport"},
    )
    viewport = clean_text(viewport_tag.get("content", "")) if viewport_tag else ""
    viewport_html = str(viewport_tag).strip()[:300] if viewport_tag else ""

    robots_directives = []
    for rtag in head.find_all(
        "meta",
        attrs={"name": lambda v: isinstance(v, str) and v.strip().lower() in ("robots", "googlebot")},
    ):
        content_val = clean_text(rtag.get("content", "")).lower()
        if content_val:
            robots_directives.extend([part.strip() for part in content_val.split(",") if part.strip()])
    is_noindex = "noindex" in robots_directives
    is_nofollow_page = "nofollow" in robots_directives

    # 6. Complete Open Graph & Twitter Card metadata
    og_data = {"title": "", "description": "", "image": "", "url": "", "type": ""}
    twitter_data = {"card": "", "title": "", "description": "", "image": ""}
    for mtag in head.find_all("meta"):
        prop = str(mtag.get("property") or mtag.get("name") or "").strip().lower()
        content_val = clean_text(mtag.get("content", ""))
        if not content_val:
            continue
        if prop == "og:title":
            og_data["title"] = content_val
        elif prop == "og:description":
            og_data["description"] = content_val
        elif prop == "og:image":
            og_data["image"] = content_val
        elif prop == "og:url":
            og_data["url"] = content_val
        elif prop == "og:type":
            og_data["type"] = content_val
        elif prop == "twitter:card":
            twitter_data["card"] = content_val
        elif prop == "twitter:title":
            twitter_data["title"] = content_val
        elif prop == "twitter:description":
            twitter_data["description"] = content_val
        elif prop == "twitter:image":
            twitter_data["image"] = content_val

    # 7. Structured Data: JSON-LD, Microdata, RDFa
    json_ld_items = []
    json_ld_invalid = []
    for stag in soup.find_all(
        "script",
        attrs={"type": lambda v: isinstance(v, str) and "ld+json" in v.lower()},
    ):
        raw_json = (stag.string or stag.get_text() or "").strip()
        if not raw_json:
            json_ld_invalid.append("Empty JSON-LD script block")
            continue
        try:
            parsed_ld = json.loads(raw_json)
            json_ld_items.append(parsed_ld)
        except json.JSONDecodeError as err:
            json_ld_invalid.append(f"Invalid JSON-LD syntax: {err.msg} (line {err.lineno})")

    microdata_types = [
        clean_text(t.get("itemtype", ""))
        for t in soup.find_all(attrs={"itemscope": True})
        if t.get("itemtype")
    ]
    rdfa_types = [
        clean_text(t.get("typeof", ""))
        for t in soup.find_all(attrs={"typeof": True})
        if t.get("typeof")
    ]

    # 8. Hreflang & Pagination
    hreflangs = []
    pagination = {"next": "", "prev": ""}
    for ltag in head.find_all("link", href=True):
        href_val = clean_text(ltag.get("href", ""))
        if not href_val:
            continue
        if _has_rel(ltag, "alternate") and ltag.get("hreflang"):
            hreflangs.append({
                "hreflang": clean_text(ltag.get("hreflang", "")),
                "href": urljoin(url, href_val),
            })
        if _has_rel(ltag, "next"):
            pagination["next"] = urljoin(url, href_val)
        if _has_rel(ltag, "prev"):
            pagination["prev"] = urljoin(url, href_val)

    # 9. Render-blocking resources & inline payload size (Performance SEO)
    render_blocking_scripts = []
    for stag in head.find_all("script", src=True):
        if stag.get("async") is None and stag.get("defer") is None and str(stag.get("type", "")).lower() != "module":
            render_blocking_scripts.append(urljoin(url, clean_text(stag.get("src", ""))))

    render_blocking_styles = []
    for ltag in head.find_all("link", href=True):
        if _has_rel(ltag, "stylesheet"):
            media = clean_text(ltag.get("media", "")).lower()
            if not media or media in ("all", "screen"):
                render_blocking_styles.append(urljoin(url, clean_text(ltag.get("href", ""))))

    inline_style_bytes = sum(len((s.string or s.get_text() or "").encode("utf-8", errors="ignore")) for s in soup.find_all("style"))
    inline_script_bytes = sum(
        len((s.string or s.get_text() or "").encode("utf-8", errors="ignore"))
        for s in soup.find_all("script")
        if not s.get("src") and "ld+json" not in str(s.get("type", "")).lower()
    )
    total_external_scripts = len(soup.find_all("script", src=True))
    total_stylesheets = len([t for t in soup.find_all("link", href=True) if _has_rel(t, "stylesheet")])

    # 10. Mobile usability signals
    fixed_width_elements = 0
    tiny_font_elements = 0
    for tag in soup.find_all(style=True):
        style_str = str(tag.get("style") or "").lower()
        w_match = re.search(r"(?:min-width|width)\s*:\s*(\d+)px", style_str)
        if w_match and int(w_match.group(1)) > 520:
            fixed_width_elements += 1
        f_match = re.search(r"font-size\s*:\s*(\d+)px", style_str)
        if f_match and int(f_match.group(1)) <= 10:
            tiny_font_elements += 1
    has_deprecated_plugins = bool(soup.find(["frameset", "frame", "object", "embed", "applet"]))

    # 11. Headings + exact sequence + empty heading detection + raw snippets
    headings = {h: [] for h in ["h1", "h2", "h3", "h4", "h5", "h6"]}
    heading_sequence = []
    empty_headings = []
    empty_heading_htmls = []
    h1_htmls = []
    for tag in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
        text = clean_text(tag.get_text(" ", strip=True))
        if text:
            headings[tag.name].append(text)
            heading_sequence.append(int(tag.name[1]))
            if tag.name == "h1" and len(h1_htmls) < 5:
                h1_htmls.append(str(tag).strip()[:240])
        else:
            empty_headings.append(tag.name.upper())
            if len(empty_heading_htmls) < 5:
                empty_heading_htmls.append(str(tag).strip()[:160])

    # 12. Images + mixed content
    images = []
    mixed_content_urls = []
    for image in soup.find_all("img"):
        raw_src = clean_text(image.get("src") or image.get("data-src") or "")
        resolved_src = urljoin(url, raw_src) if raw_src else ""
        if is_https and raw_src.lower().startswith("http://"):
            mixed_content_urls.append(raw_src)
        images.append({
            "src": resolved_src,
            "alt": image.get("alt"),
            "title": image.get("title", ""),
            "width": image.get("width"),
            "height": image.get("height"),
            "loading": clean_text(image.get("loading", "")),
            "raw_html": str(image).strip()[:260],
        })

    if is_https:
        for tag in soup.find_all(["script", "iframe", "video", "audio", "source"], src=True):
            s = clean_text(tag.get("src", ""))
            if s.lower().startswith("http://"):
                mixed_content_urls.append(s)
        for tag in soup.find_all("form", action=True):
            act = clean_text(tag.get("action", ""))
            if act.lower().startswith("http://"):
                mixed_content_urls.append(act)
        for tag in soup.find_all("link", href=True):
            if _has_rel(tag, "stylesheet"):
                h = clean_text(tag.get("href", ""))
                if h.lower().startswith("http://"):
                    mixed_content_urls.append(h)

    # 13. Links (keeping full link_details for duplicate link detection!)
    internal_links = []
    external_links = []
    link_details = []
    nofollow_links = []

    for link in soup.find_all("a", href=True):
        href = clean_text(link.get("href", ""))
        if not href or href.startswith("#"):
            continue

        absolute_url = urljoin(url, href)
        parsed_link = urlparse(absolute_url)
        if parsed_link.scheme not in ("http", "https"):
            continue

        link_domain = _canonical_domain(parsed_link.hostname)
        anchor_text, name_source = get_accessible_link_text(link, soup)
        is_nofollow = _has_rel(link, "nofollow")
        link_type = "internal" if link_domain == base_domain else "external"

        link_details.append({
            "url": absolute_url,
            "anchor_text": anchor_text,
            "accessible_name_source": name_source,
            "type": link_type,
            "nofollow": is_nofollow,
            "raw_html": str(link).strip()[:240],
        })

        if is_nofollow:
            nofollow_links.append(absolute_url)

        if link_type == "internal":
            internal_links.append(absolute_url)
        else:
            external_links.append(absolute_url)

    # 14. Visible body content & main content (boilerplate-reduced for accurate duplicate-content checks)
    content_root = soup.body or soup
    for element in content_root(["script", "style", "noscript", "svg"]):
        element.decompose()

    content = clean_text(content_root.get_text(separator=" ", strip=True))

    main_node = content_root.find("main") or content_root.find("article")
    if main_node:
        main_content = clean_text(main_node.get_text(separator=" ", strip=True))
    else:
        for chrome in content_root(["nav", "header", "footer"]):
            chrome.decompose()
        main_content = clean_text(content_root.get_text(separator=" ", strip=True)) or content

    return {
        "url": url,
        "status_code": status_code,
        "html_lang": html_lang,
        "title": title,
        "title_count": title_count,
        "title_html": title_html,
        "meta_description": description,
        "meta_description_present": meta_description_present,
        "meta_description_count": meta_description_count,
        "meta_description_html": meta_description_html,
        "canonical": canonical,
        "canonical_raw": canonical_raw,
        "canonical_count": canonical_count,
        "canonical_urls": list(dict.fromkeys(canonical_urls)),
        "canonical_html": canonical_html,
        "viewport": viewport,
        "viewport_html": viewport_html,
        "robots_directives": robots_directives,
        "is_noindex": is_noindex,
        "is_nofollow_page": is_nofollow_page,
        "open_graph": og_data,
        "twitter_card": twitter_data,
        "json_ld_items": json_ld_items,
        "json_ld_count": len(json_ld_items),
        "json_ld_invalid": json_ld_invalid,
        "microdata_types": microdata_types,
        "rdfa_types": rdfa_types,
        "hreflangs": hreflangs,
        "pagination": pagination,
        "headings": headings,
        "heading_sequence": heading_sequence,
        "empty_headings": empty_headings,
        "empty_heading_htmls": empty_heading_htmls,
        "h1_htmls": h1_htmls,
        "images": images,
        "mixed_content_urls": list(dict.fromkeys(mixed_content_urls)),
        "internal_links": list(dict.fromkeys(internal_links)),
        "external_links": list(dict.fromkeys(external_links)),
        "nofollow_links": list(dict.fromkeys(nofollow_links)),
        "link_details": link_details,
        "dom_node_count": dom_node_count,
        "render_blocking_scripts": list(dict.fromkeys(render_blocking_scripts)),
        "render_blocking_styles": list(dict.fromkeys(render_blocking_styles)),
        "inline_style_bytes": inline_style_bytes,
        "inline_script_bytes": inline_script_bytes,
        "total_external_scripts": total_external_scripts,
        "total_stylesheets": total_stylesheets,
        "fixed_width_elements": fixed_width_elements,
        "tiny_font_elements": tiny_font_elements,
        "has_deprecated_plugins": has_deprecated_plugins,
        "content": content,
        "main_content": main_content,
        "word_count": count_words(content),
        "html": html,
    }
