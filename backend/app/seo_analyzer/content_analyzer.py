"""Module: content_analyzer.
Analyze On-Page & Content SEO: titles, title relevance, meta descriptions,
headings & hierarchy, word count, and keyword stuffing indicators.
"""

from collections import Counter
import re

from app.config.settings import settings
from app.seo_analyzer.text_metrics import (
    GOOGLE_DESC_FONT_PX,
    GOOGLE_TITLE_FONT_PX,
    count_words,
    lang_matches_content,
    serp_pixel_width,
)

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "your", "our", "are",
    "was", "were", "have", "has", "had", "not", "but", "you", "all", "can",
    "about", "into", "more", "home", "page", "site", "website", "will", "their",
    "they", "them", "what", "when", "where", "which", "who", "how", "why",
    "best", "top", "new", "get", "use", "using", "also", "than", "then", "its",
}


def _tokenize(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-zA-Z0-9]{3,}", (text or "").lower()) if w not in STOPWORDS]


def _find_heading_hierarchy_skips(sequence: list[int]) -> list[str]:
    skips = []
    if not sequence:
        return skips
    for i in range(1, len(sequence)):
        prev_lvl, curr_lvl = sequence[i - 1], sequence[i]
        if curr_lvl - prev_lvl > 1:
            skips.append(f"H{prev_lvl} -> H{curr_lvl}")
    return list(dict.fromkeys(skips))


def extract_top_keywords(text: str, limit: int = 5) -> list[dict]:
    tokens = _tokenize(text)
    if not tokens:
        return []
    total = len(tokens)
    return [
        {"keyword": w, "count": c, "density_pct": round((c / total) * 100, 1)}
        for w, c in Counter(tokens).most_common(limit)
    ]


def analyze_content(page):
    issues = []

    url = page.get("url", "")
    content = (page.get("content") or "").strip()
    word_count = page.get("word_count")
    if word_count is None:
        word_count = count_words(content)

    title = (page.get("title") or "").strip()
    meta_description = (page.get("meta_description") or "").strip()
    meta_desc_present = page.get("meta_description_present", bool(meta_description))

    headings = page.get("headings") or {}
    h1_headings = headings.get("h1", [])
    h2_headings = headings.get("h2", [])
    heading_sequence = page.get("heading_sequence") or []
    empty_headings = page.get("empty_headings") or []
    title_count = page.get("title_count", 1 if title else 0)
    meta_desc_count = page.get("meta_description_count", 1 if meta_desc_present else 0)

    title_min = settings.TITLE_MIN_PIXELS
    title_max = settings.TITLE_MAX_PIXELS
    desc_min = settings.META_DESC_MIN_PIXELS
    desc_max = settings.META_DESC_MAX_PIXELS
    title_px = serp_pixel_width(title, GOOGLE_TITLE_FONT_PX)
    desc_px = serp_pixel_width(meta_description, GOOGLE_DESC_FONT_PX)
    low_words = settings.LOW_WORD_COUNT_THRESHOLD

    # 1. Empty page content / low word count
    if not content or word_count == 0:
        issues.append({
            "title": "Empty page content",
            "category": "On-Page SEO",
            "scope": "page",
            "severity": "Critical",
            "page_url": url,
            "current_value": "0 words",
            "explanation": "No readable text content was extracted from this page, leaving search engines with no content signal to index.",
            "description": "No readable text content was extracted from this page.",
            "suggested_fix": "Add original, structured body copy describing the topic of this page.",
        })
    elif word_count < low_words:
        issues.append({
            "title": "Low word count",
            "category": "On-Page SEO",
            "scope": "page",
            "severity": "Medium",
            "page_url": url,
            "current_value": f"{word_count} words (recommended >= {low_words})",
            "explanation": f"This page has {word_count} extracted words, below the configured {low_words}-word thin-content review guideline.",
            "description": f"Page contains fewer than {low_words} extracted words.",
            "suggested_fix": "Expand thin pages with clear, helpful copy addressing visitor intent.",
        })

    # 2. Page title checks
    if title_count > 1:
        issues.append({
            "title": "Multiple title tags on page",
            "category": "On-Page SEO",
            "scope": "page",
            "severity": "Medium",
            "page_url": url,
            "current_value": f"{title_count} <title> tags in <head>",
            "explanation": "Having more than one <title> tag in the document creates ambiguity over which title search engines display.",
            "description": f"{title_count} <title> elements detected on a single page.",
            "suggested_fix": "Keep strictly one unique <title> tag inside <head>.",
        })

    if not title:
        issues.append({
            "title": "Missing page title",
            "category": "On-Page SEO",
            "scope": "page",
            "severity": "Critical",
            "page_url": url,
            "current_value": "Absent or empty <title>",
            "explanation": "No non-empty <title> tag was found in the HTML <head>. Title tags are primary ranking and SERP click-through signals.",
            "description": "No page title tag was detected.",
            "suggested_fix": f"Add a unique, descriptive <title> tag (about {title_min}–{title_max} px wide in Google, roughly 30–60 characters in English).",
        })
    elif title_px < title_min:
        issues.append({
            "title": "Page title too short",
            "category": "On-Page SEO",
            "scope": "page",
            "severity": "Low",
            "page_url": url,
            "current_value": f"{title} ({len(title)} chars, ~{title_px} px)",
            "explanation": f"The title is about {title_px} px wide in Google results (recommended {title_min}–{title_max} px), leaving room for more descriptive keywords.",
            "description": f"Title is narrower than {title_min} px in Google results.",
            "suggested_fix": "Make the title more descriptive using relevant primary keywords.",
        })
    elif title_px > title_max:
        issues.append({
            "title": "Page title too long",
            "category": "On-Page SEO",
            "scope": "page",
            "severity": "Medium",
            "page_url": url,
            "current_value": f"{title} ({len(title)} chars, ~{title_px} px)",
            "explanation": f"The title is about {title_px} px wide; Google shows about {title_max} px on desktop and cuts the rest with '...'.",
            "description": f"Title is wider than {title_max} px and will likely be truncated in Google.",
            "suggested_fix": f"Shorten the title to under ~{title_max} px (roughly 60 English characters; fewer for wide scripts like Chinese) and keep primary keywords near the start.",
        })

    # 3. Title relevance to page content
    if title and word_count >= 50:
        title_tokens = set(_tokenize(title))
        body_tokens = set(_tokenize(content + " " + " ".join(h1_headings)))
        if len(title_tokens) >= 2:
            overlap = title_tokens.intersection(body_tokens)
            if len(overlap) == 0:
                issues.append({
                    "title": "Low title relevance to page content",
                    "category": "On-Page SEO",
                    "scope": "page",
                    "severity": "Low",
                    "page_url": url,
                    "current_value": f'Title "{title}" shares 0 key terms with body content',
                    "explanation": "None of the primary keywords in the <title> appear in the visible body copy or H1, which may signal weak topical alignment.",
                    "description": "Title keywords do not appear in the visible page content.",
                    "suggested_fix": "Align the page title with the primary topic and terminology used in the H1 and opening paragraph.",
                })

    # 4. Meta description checks (only report missing when absent or empty)
    if meta_desc_count > 1:
        issues.append({
            "title": "Multiple meta description tags on page",
            "category": "On-Page SEO",
            "scope": "page",
            "severity": "Low",
            "page_url": url,
            "current_value": f"{meta_desc_count} <meta name=\"description\"> tags",
            "explanation": "Multiple meta description tags on one page can cause search engines to ignore your preferred summary.",
            "description": f"{meta_desc_count} meta description tags found on the same page.",
            "suggested_fix": "Remove duplicate meta description tags so only one remains in <head>.",
        })

    if not meta_desc_present or not meta_description:
        issues.append({
            "title": "Missing meta description",
            "category": "On-Page SEO",
            "scope": "page",
            "severity": "High",
            "page_url": url,
            "current_value": "Empty content attribute" if meta_desc_present else "Tag absent from <head>",
            "explanation": "No non-empty <meta name=\"description\"> tag was found in the HTML <head>.",
            "description": "Meta description tag is absent or empty.",
            "suggested_fix": f"Add a unique <meta name=\"description\"> tag (about {desc_min}–{desc_max} px wide in Google, roughly 70–155 characters in English) summarizing the page.",
        })
    elif desc_px < desc_min:
        issues.append({
            "title": "Meta description too short",
            "category": "On-Page SEO",
            "scope": "page",
            "severity": "Low",
            "page_url": url,
            "current_value": f"{meta_description} ({len(meta_description)} chars, ~{desc_px} px)",
            "explanation": f"The meta description is about {desc_px} px wide in Google results (recommended {desc_min}–{desc_max} px).",
            "description": f"Meta description is narrower than {desc_min} px in Google results.",
            "suggested_fix": f"Expand the description to about {desc_min}–{desc_max} px (roughly 70–155 English characters) to clearly explain the page value.",
        })
    elif desc_px > desc_max:
        issues.append({
            "title": "Meta description too long",
            "category": "On-Page SEO",
            "scope": "page",
            "severity": "Low",
            "page_url": url,
            "current_value": f"{meta_description[:120]}... ({len(meta_description)} chars, ~{desc_px} px)",
            "explanation": f"The meta description is about {desc_px} px wide; Google shows about {desc_max} px on desktop and truncates the rest.",
            "description": f"Meta description is wider than {desc_max} px and will likely be truncated in Google.",
            "suggested_fix": f"Trim the meta description to under ~{desc_max} px (roughly 155 English characters; fewer for wide scripts) while keeping the key message intact.",
        })

    # 4b. Page language: <html lang> present and matching the visible text
    lang_check = lang_matches_content(page.get("html_lang"), content)
    if lang_check["status"] == "missing" and content:
        suggestion = lang_check["suggested_lang"]
        issues.append({
            "title": "Missing lang attribute on <html>",
            "category": "Technical SEO",
            "scope": "page",
            "severity": "Low",
            "page_url": url,
            "current_value": "<html> has no lang attribute",
            "explanation": "The lang attribute tells search engines and screen readers which language the page is in. Without it, Google has to guess, which can affect which country/language results the page appears in.",
            "description": "The <html> element does not declare the page language.",
            "suggested_fix": f'Add the page language to the opening tag, e.g. <html lang="{suggestion or "en"}">.',
        })
    elif lang_check["status"] == "mismatch":
        issues.append({
            "title": "Page language does not match the lang attribute",
            "category": "Technical SEO",
            "scope": "page",
            "severity": "Medium",
            "page_url": url,
            "current_value": (
                f'<html lang="{lang_check["html_lang"]}"> but {round(lang_check["script_share"] * 100)}% of the text is '
                f'{lang_check["detected_script_name"]} script'
            ),
            "explanation": "The declared language does not match the language the page is actually written in. This can send the page to the wrong language/country results and confuses screen readers.",
            "description": "Declared <html lang> does not match the page's visible text.",
            "suggested_fix": (
                f'Set the lang attribute to the real page language'
                + (f', e.g. <html lang="{lang_check["suggested_lang"]}">' if lang_check["suggested_lang"] else "")
                + ". On multilingual sites, set it per page and add hreflang tags."
            ),
        })

    # 5. Headings & hierarchy
    if not h1_headings:
        issues.append({
            "title": "Missing H1 heading",
            "category": "On-Page SEO",
            "scope": "page",
            "severity": "High",
            "page_url": url,
            "current_value": "0 <h1> tags",
            "explanation": "No <h1> heading was found on this page. A clear H1 helps search engines and visitors identify the primary topic.",
            "description": "No H1 heading was detected on the page.",
            "suggested_fix": "Add one descriptive <h1> heading near the top of the main content area.",
        })
    elif len(h1_headings) > 1:
        issues.append({
            "title": "Multiple H1 headings",
            "category": "On-Page SEO",
            "scope": "page",
            "severity": "Low",
            "page_url": url,
            "current_value": f"{len(h1_headings)} <h1> tags found",
            "explanation": f"{len(h1_headings)} <h1> elements were found on the same page. A single primary H1 maintains a cleaner document outline.",
            "description": f"{len(h1_headings)} H1 headings were detected.",
            "suggested_fix": "Keep one primary <h1> and convert secondary headings to <h2>.",
        })

    if word_count >= low_words and not h2_headings:
        issues.append({
            "title": "Missing H2 headings",
            "category": "On-Page SEO",
            "scope": "page",
            "severity": "Info",
            "page_url": url,
            "current_value": "0 <h2> tags",
            "explanation": "Breaking longer pages into <h2> subheadings improves readability and semantic structure.",
            "description": "No H2 subheadings were detected on this content page.",
            "suggested_fix": "Organize main page sections with clear, descriptive <h2> subheadings.",
        })

    if empty_headings:
        issues.append({
            "title": "Empty heading tags detected",
            "category": "On-Page SEO",
            "scope": "page",
            "severity": "Low",
            "page_url": url,
            "current_value": f"{len(empty_headings)} empty heading(s): {', '.join(empty_headings[:6])}",
            "explanation": "Empty heading tags (e.g. <h1></h1> or <h2></h2>) confuse screen readers and dilute document outline signals.",
            "description": f"{len(empty_headings)} heading tag(s) contain no visible text.",
            "suggested_fix": "Add meaningful text inside each heading tag or remove unused empty heading elements.",
        })

    hierarchy_jumps = _find_heading_hierarchy_skips(heading_sequence)
    if hierarchy_jumps:
        joined = ", ".join(hierarchy_jumps[:4])
        issues.append({
            "title": "Improper heading hierarchy",
            "category": "On-Page SEO",
            "scope": "page",
            "severity": "Low",
            "page_url": url,
            "current_value": f"Skipped heading level(s): {joined}",
            "explanation": f"Heading levels skip sequentially ({joined}), weakening semantic structure and accessibility.",
            "description": f"Heading levels jump out of sequence ({joined}).",
            "suggested_fix": "Use sequential heading levels (H1 -> H2 -> H3) without skipping levels.",
        })

    # 6. Keyword stuffing indicator (non-stopword density >= 6.5% and count >= 12 on substantive pages)
    if word_count >= 120:
        tokens = _tokenize(content)
        if tokens:
            top_word, top_count = Counter(tokens).most_common(1)[0]
            density = (top_count / max(1, word_count)) * 100
            if top_count >= 12 and density >= 6.5:
                issues.append({
                    "title": "Keyword stuffing indicator",
                    "category": "On-Page SEO",
                    "scope": "page",
                    "severity": "Medium",
                    "page_url": url,
                    "current_value": f'"{top_word}" appears {top_count} times ({density:.1f}% density)',
                    "explanation": f'The term "{top_word}" repeats unusually frequently ({density:.1f}% of words), which can appear unnatural or over-optimized.',
                    "description": f'High keyword repetition detected for "{top_word}" ({density:.1f}%).',
                    "suggested_fix": "Use natural phrasing and related synonyms instead of repeating the same keyword excessively.",
                })

    return issues
