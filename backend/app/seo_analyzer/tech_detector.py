"""Wappalyzer-style technology detection.

Matches fingerprints (HTML, script URLs, HTTP headers, cookie names, meta tags)
against crawled pages and returns the detected stack with versions, categories,
evidence and how SEO Pilot can apply fixes on that platform.

Fingerprints live in tech_fingerprints.py. Files in the community Wappalyzer
JSON format (e.g. the webappanalyzer project) can also be loaded with
load_wappalyzer_json() - check their licence before using them commercially.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.seo_analyzer.tech_fingerprints import AUTOFIX, CATEGORIES, TECHNOLOGIES

MAX_PAGES_TO_SCAN = 8          # homepage + a few more is enough for site-wide stack
MAX_HTML_CHARS = 400_000       # keep regex time bounded on huge pages

_META_RE = re.compile(
    r"<meta\s+[^>]*?(?:name|property)\s*=\s*[\"']([^\"']+)[\"'][^>]*?content\s*=\s*[\"']([^\"']*)[\"']"
    r"|<meta\s+[^>]*?content\s*=\s*[\"']([^\"']*)[\"'][^>]*?(?:name|property)\s*=\s*[\"']([^\"']+)[\"']",
    re.I,
)
_SCRIPT_SRC_RE = re.compile(r"<script[^>]+src\s*=\s*[\"']([^\"']+)[\"']", re.I)

# Platform priority when choosing the "primary platform" for auto-fix
_PRIMARY_ORDER = ("wordpress", "shopify", "api_partial", "code_access", "manual")


def _compile(pattern: str) -> tuple[re.Pattern, str | None]:
    """Split a Wappalyzer pattern 'regex\\;version:\\1' into (compiled regex, version template)."""
    version_tpl = None
    parts = pattern.split("\\;")
    regex = parts[0]
    for extra in parts[1:]:
        if extra.startswith("version:"):
            version_tpl = extra[len("version:"):]
    try:
        return re.compile(regex, re.I), version_tpl
    except re.error:
        return re.compile(re.escape(regex), re.I), version_tpl


def _as_list(v) -> list:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _prepare(techs: dict) -> dict[str, dict]:
    prepared = {}
    for name, fp in techs.items():
        prepared[name] = {
            "cats": fp.get("cats", []),
            "autofix": fp.get("autofix"),
            "implies": [str(i).split("\\;")[0] for i in _as_list(fp.get("implies"))],
            "html": [_compile(p) for p in _as_list(fp.get("html"))],
            "scriptSrc": [_compile(p) for p in _as_list(fp.get("scriptSrc"))],
            "headers": {k.lower(): (_compile(v) if v else None) for k, v in (fp.get("headers") or {}).items()},
            "cookies": {k.lower() for k in (fp.get("cookies") or {})},
            "url": [_compile(p) for p in _as_list(fp.get("url"))],
            "meta": {k.lower(): _compile(v) for k, v in (fp.get("meta") or {}).items()},
        }
    return prepared


@lru_cache(maxsize=1)
def _builtin_fingerprints() -> dict[str, dict]:
    return _prepare(TECHNOLOGIES)


def load_wappalyzer_json(folder: str | Path) -> dict[str, dict]:
    """Load extra fingerprints from Wappalyzer-format JSON files (a-z.json) in a folder."""
    merged: dict[str, Any] = {}
    for f in sorted(Path(folder).glob("*.json")):
        try:
            merged.update(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return _prepare(merged)


def _version_from(match: re.Match, tpl: str | None) -> str:
    if not tpl:
        return ""
    out = tpl
    for i, g in enumerate(match.groups(), start=1):
        out = out.replace(f"\\{i}", g or "")
    out = out.strip()
    return out if re.search(r"\d", out) else ""


def _page_signals(page: dict) -> dict:
    html = str(page.get("html") or "")[:MAX_HTML_CHARS]
    metas: dict[str, list[str]] = {}
    for m in _META_RE.finditer(html):
        name = (m.group(1) or m.group(4) or "").lower()
        content = m.group(2) if m.group(1) else (m.group(3) or "")
        if name:
            metas.setdefault(name, []).append(content)
    return {
        "url": page.get("url") or "",
        "html": html,
        "scripts": _SCRIPT_SRC_RE.findall(html),
        "headers": {str(k).lower(): str(v) for k, v in (page.get("response_headers") or {}).items()},
        "cookies": {str(c).lower() for c in (page.get("cookie_names") or [])},
        "meta": metas,
    }


def _match_tech(fp: dict, sig: dict) -> tuple[bool, str, str]:
    """Return (matched, version, evidence) for one technology on one page."""
    version, evidence = "", ""

    def hit(kind: str, detail: str, m: re.Match | None = None, tpl: str | None = None):
        nonlocal version, evidence
        if m is not None and not version:
            version = _version_from(m, tpl)
        if not evidence:
            evidence = f"{kind}: {detail[:90]}"

    matched = False
    for name, rx in fp["headers"].items():
        if name in sig["headers"]:
            val = sig["headers"][name]
            if rx is None:
                matched = True
                hit("header", f"{name}")
            else:
                m = rx[0].search(val)
                if m:
                    matched = True
                    hit("header", f"{name}: {val}", m, rx[1])
    for c in fp["cookies"]:
        if c in sig["cookies"]:
            matched = True
            hit("cookie", c)
    for name, rx in fp["meta"].items():
        for val in sig["meta"].get(name, []):
            m = rx[0].search(val)
            if m:
                matched = True
                hit("meta", f'{name}="{val}"', m, rx[1])
    for rx, tpl in fp["url"]:
        m = rx.search(sig["url"])
        if m:
            matched = True
            hit("page address", sig["url"], m, tpl)
    for rx, tpl in fp["scriptSrc"]:
        for src in sig["scripts"]:
            m = rx.search(src)
            if m:
                matched = True
                hit("script", src, m, tpl)
                break
    for rx, tpl in fp["html"]:
        m = rx.search(sig["html"])
        if m:
            matched = True
            hit("html", m.group(0), m, tpl)
    return matched, version, evidence


def detect_technologies(pages: list[dict], fingerprints: dict[str, dict] | None = None) -> dict:
    """Detect the technology stack across crawled pages."""
    fps = fingerprints or _builtin_fingerprints()
    candidates = [p for p in (pages or []) if p.get("html") or p.get("response_headers")]
    candidates = sorted(candidates, key=lambda p: p.get("depth", 99))[:MAX_PAGES_TO_SCAN]

    found: dict[str, dict] = {}
    for page in candidates:
        sig = _page_signals(page)
        for name, fp in fps.items():
            ok, version, evidence = _match_tech(fp, sig)
            if not ok:
                continue
            entry = found.setdefault(name, {"pages": 0, "version": "", "evidence": evidence, "found_on": sig["url"]})
            entry["pages"] += 1
            if version and not entry["version"]:
                entry["version"] = version

    # A WordPress-only tool seen just by a class name is a guess: any website can use that
    # name. Keep it only when WordPress itself, a /wp-... path or the tool's own comment is there.
    if "WordPress" not in found:
        for name in [n for n in found if "WordPress" in fps[n]["implies"]]:
            evidence = found[name]["evidence"]
            if evidence.startswith("html: ") and "wp-" not in evidence and "<!--" not in evidence:
                del found[name]

    # Add implied technologies (e.g. WooCommerce -> WordPress -> PHP)
    queue = list(found)
    while queue:
        name = queue.pop()
        for implied in fps.get(name, {}).get("implies", []):
            if implied in fps and implied not in found:
                found[implied] = {"pages": 0, "version": "", "evidence": f"implied by {name}", "found_on": "", "implied": True}
                queue.append(implied)

    techs = []
    for name, info in found.items():
        fp = fps.get(name, {})
        cats = [CATEGORIES.get(c, str(c)) for c in fp.get("cats", [])]
        techs.append({
            "name": name,
            "version": info["version"],
            "categories": cats,
            "confidence": 70 if info.get("implied") else 100,
            "evidence": info["evidence"],
            "found_on": info["found_on"],
            "pages_matched": info["pages"],
            "autofix": fp.get("autofix"),
        })

    cat_order = list(CATEGORIES.values())
    techs.sort(key=lambda t: (cat_order.index(t["categories"][0]) if t["categories"] and t["categories"][0] in cat_order else 99, t["name"]))

    # Primary platform = the most fix-friendly CMS/e-commerce/builder/framework found
    primary = None
    for level in _PRIMARY_ORDER:
        for t in techs:
            if t["autofix"] == level and t["confidence"] == 100 and any(
                c in t["categories"] for c in ("CMS", "E-commerce", "Website builder", "JavaScript framework",
                                               "Web framework", "Static site generator", "Page builder")
            ):
                primary = t
                break
        if primary:
            break

    autofix_key = primary["autofix"] if primary else "manual"
    primary_name = primary["name"] if primary else None
    if not primary:
        # No known platform, but the language is visible: a hand-coded site
        language = next((t for t in techs if "Programming language" in t["categories"] and t["confidence"] == 100), None)
        if language:
            primary_name, autofix_key = f"Custom {language['name']} website", "code_access"
    by_category: dict[str, list[str]] = {}
    for t in techs:
        for c in t["categories"]:
            by_category.setdefault(c, []).append(t["name"] + (f" {t['version']}" if t["version"] else ""))

    return {
        "technologies": techs,
        "total": len(techs),
        "by_category": by_category,
        "primary_platform": primary_name,
        "primary_platform_version": primary["version"] if primary else "",
        "autofix_level": autofix_key,
        "autofix_message": AUTOFIX.get(autofix_key, AUTOFIX["manual"]),
        "pages_scanned": len(candidates),
        "data_source": "SEO Pilot fingerprints (HTML, scripts, headers, cookies, meta)",
    }


def known_technologies() -> list[dict]:
    """Everything the detector can recognise, for the search."""
    return [
        {"name": name, "category": ", ".join(CATEGORIES.get(c, str(c)) for c in fp.get("cats", []))}
        for name, fp in TECHNOLOGIES.items()
    ]