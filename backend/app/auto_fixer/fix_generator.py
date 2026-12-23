"""Turn audit issues into ready-made fixes. Rule based: no AI and no credits.

Every fix is one of two kinds:
  code  - markup or server config to paste. Text only the site owner can know is
          left as a [placeholder in square brackets] and needs_input is True.
  steps - numbered instructions, for issues no snippet can solve.

Values come from the audit (real tags, page titles, links). Nothing is invented,
and audit measurements such as "(71 chars, ~702 px)" never end up in the code.
"""

import json
import re
from collections import Counter
from difflib import SequenceMatcher
from html import escape, unescape
from urllib.parse import unquote, urljoin, urlparse
from xml.sax.saxutils import escape as xml_escape

MAX_PAGES = 10
MAX_SITEMAP_URLS = 500
PLACEHOLDER = re.compile(r"\[[A-Za-z][^\[\]\n]{3,}\]")
MEASUREMENT = re.compile(r"\s*\(\d+ chars?(?:, ~?\d+ px)?\)\s*$")
FILE_EXT = re.compile(r"\.(php|html?|aspx?|jsp)$", re.I)

HEAD = "Inside <head> of the page"
BODY = "In the page's HTML"
HTACCESS = "In the .htaccess file in your website's main folder"
NGINX = "Inside the server { } block of your Nginx config"


# ---------------------------------------------------------------- small helpers

def _attr(value) -> str:
    """For double-quoted attributes, so single quotes can stay readable."""
    return escape(" ".join(str(value or "").split()), quote=True).replace("&#x27;", "'")


def _text(value) -> str:
    return escape(" ".join(str(value or "").split()), quote=False)


def _host(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""


def _is_host(host: str, *domains: str) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def _origin(url: str) -> str:
    parsed = urlparse(url or "")
    return f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else ""


def _key(url: str) -> str:
    parsed = urlparse(url or "")
    query = f"?{parsed.query}" if parsed.query else ""
    return f"{_host(url)}{(parsed.path or '/').rstrip('/')}{query}"


def _squash(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (value or "").lower())


def _page_label(page_url: str) -> str:
    segment = unquote((urlparse(page_url or "").path or "").strip("/").split("/")[-1])
    return re.sub(r"[-_]+", " ", FILE_EXT.sub("", segment)).strip().title() or "Home"


def _segments(title: str) -> list[str]:
    return [p.strip() for p in re.split(r"\s+[|–—·-]\s+", title or "") if p.strip()]


def _shorten(value: str, limit: int) -> str:
    """Shorten at a natural break. Whole title parts are preferred over cut words."""
    clean = " ".join((value or "").split())
    if len(clean) <= limit:
        return clean
    for match in reversed(list(re.finditer(r"\s+[|–—·-]\s+|:\s+", clean))):
        if 15 <= match.start() <= limit:
            return clean[: match.start()].strip()
    return clean[: limit + 1].rsplit(" ", 1)[0].strip(" |-–—:;,&")


def _tags(html: str, name: str) -> list[str]:
    """Complete <name …> tags only: the audit cuts long markup off mid-tag."""
    return re.findall(rf"<{name}\b(?:[^>\"']|\"[^\"]*\"|'[^']*')*>", html or "", flags=re.I)


def _elements(html: str, name: str) -> list[str]:
    return re.findall(
        rf"<{name}\b(?:[^>\"']|\"[^\"]*\"|'[^']*')*>.*?</{name}\s*>", html or "", flags=re.I | re.S
    )


def _get(tag: str, attribute: str) -> str:
    match = re.search(rf"(?<![\w-]){attribute}\s*=\s*(\"([^\"]*)\"|'([^']*)')", tag or "", flags=re.I)
    return unescape((match.group(2) if match.group(2) is not None else match.group(3)) or "") if match else ""


def _set(tag: str, attribute: str, value: str) -> str:
    """Set an attribute on the first tag in the markup, leaving the rest untouched."""
    new = f'{attribute}="{_attr(value)}"'
    opening = re.match(r"<\w+(?:[^>\"']|\"[^\"]*\"|'[^']*')*>", tag)
    if not opening:
        return tag
    head, rest = opening.group(0), tag[opening.end():]
    pattern = rf"(?<![\w-]){attribute}\s*=\s*(\"[^\"]*\"|'[^']*')"
    if re.search(pattern, head, flags=re.I):
        head = re.sub(pattern, lambda _: new, head, count=1, flags=re.I)
    else:
        head = re.sub(r"\s*(/?)>$", lambda m: f" {new}{' /' if m.group(1) else ''}>", head)
    return head + rest


def _steps(*lines: str) -> str:
    return "\n".join(f"{n}. {line}" for n, line in enumerate((x for x in lines if x), start=1))


def _meta(name: str, content: str, prop: bool = False) -> str:
    return f'<meta {"property" if prop else "name"}="{name}" content="{_attr(content)}" />'


def _json_ld(data: dict) -> str:
    # "<" is escaped so a value can never close the script tag early.
    body = json.dumps(data, indent=2, ensure_ascii=False).replace("<", "\\u003c")
    return f'<script type="application/ld+json">\n{body}\n</script>'


def _link_label(url: str) -> str:
    """An accessible name for an icon link, or a placeholder when unknown."""
    host, scheme = _host(url), urlparse(url).scheme.lower()
    if scheme == "tel":
        return "Call us"
    if scheme == "mailto":
        return "Email us"
    for domains, label in (
        (("facebook.com", "fb.com"), "Facebook"),
        (("twitter.com", "x.com"), "X (Twitter)"),
        (("linkedin.com",), "LinkedIn"),
        (("instagram.com",), "Instagram"),
        (("youtube.com", "youtu.be"), "YouTube"),
        (("whatsapp.com", "wa.me"), "WhatsApp"),
        (("github.com",), "GitHub"),
        (("pinterest.com",), "Pinterest"),
        (("tiktok.com",), "TikTok"),
        (("t.me", "telegram.me"), "Telegram"),
    ):
        if _is_host(host, *domains):
            return label
    label = _page_label(url)
    return label if label != "Home" and re.search(r"[A-Za-z]{3}", label) else "[Where this link goes]"


def _alt_for(src: str) -> str:
    """Use the file name only when it reads like words, not an upload id."""
    name = re.sub(r"\.[a-z0-9]+$", "", unquote((urlparse(src).path or "").split("/")[-1]), flags=re.I)
    words = re.sub(r"[-_]+", " ", name).strip()
    generic = re.fullmatch(r"(img|image|photo|pic|banner|slide|untitled|screenshot|dsc)?\s*\d*", words, flags=re.I)
    if generic or re.search(r"\d{4,}", words) or not re.search(r"[A-Za-z]{3}", words):
        return "[What this image shows]"
    return words[:1].upper() + words[1:]


# ---------------------------------------------------------------- audit context

class _Site:
    """What the latest audit knows about the website."""

    def __init__(self, website_url: str, pages=None, report=None):
        report = report or {}
        self.url = website_url or ""
        self.pages = [p for p in (pages or []) if isinstance(p, dict) and p.get("url")]
        self.by_key = {_key(p["url"]): p for p in self.pages}
        self.ok_pages = [p for p in self.pages if 200 <= int(p.get("status_code") or 0) < 300]
        self.brand = self._find_brand()

        social = ((report.get("off_page_seo") or {}).get("social_and_brand") or {}).get("profiles") or []
        self.socials = list(dict.fromkeys(
            p["url"] for p in social
            if isinstance(p, dict) and p.get("url") and not p.get("is_broken") and "..." not in p["url"]
        ))

        technologies = report.get("technologies") or {}
        items = technologies.get("technologies") if isinstance(technologies, dict) else technologies
        names = {str(t.get("name", "")).lower() for t in (items or []) if isinstance(t, dict)}
        self.nginx = "nginx" in names and not names & {"apache", "apache http server", "litespeed"}

    def _find_brand(self) -> str:
        """The site's own spelling of its name from page titles, else the domain."""
        root = (_host(self.url) or "website").split(".")[0]
        found = Counter(
            part for page in self.ok_pages for part in _segments(str(page.get("title") or ""))
            if _squash(root) and _squash(root) in _squash(part) and len(part) <= 40
        )
        return found.most_common(1)[0][0] if found else re.sub(r"[-_]+", " ", root).title()

    def page(self, url: str) -> dict:
        return self.by_key.get(_key(url), {})

    def title(self, url: str) -> str:
        return " ".join(str(self.page(url).get("title") or "").split())

    def topic(self, url: str) -> str:
        """The page's own topic from its title, or "" when the title only names the brand."""
        parts = _segments(self.title(url))
        return parts[0] if parts and _squash(self.brand) not in _squash(parts[0]) else ""

    def closest(self, broken_url: str) -> str:
        """A working page whose address looks like the broken one, else ""."""
        def stem(url):
            return _squash(FILE_EXT.sub("", (urlparse(url).path or "").strip("/")))

        wanted, best, best_score = stem(broken_url), "", 0.0
        for page in self.ok_pages:
            candidate = stem(page["url"])
            if not wanted or not candidate or _host(page["url"]) != _host(broken_url):
                continue
            score = SequenceMatcher(None, wanted, candidate).ratio()
            if min(len(wanted), len(candidate)) >= 5 and (wanted.startswith(candidate) or candidate.startswith(wanted)):
                score = max(score, 0.8)
            if score > best_score:
                best, best_score = page["url"], score
        return best if best_score >= 0.65 else ""


class _Issue:
    """One audit issue with its values cleaned up."""

    def __init__(self, raw: dict, site: _Site):
        self.site = site
        self.title = str(raw.get("title") or "SEO issue")
        self.severity = str(raw.get("severity") or "Low")
        self.found = str(raw.get("current_value") or "").strip()
        self.value = MEASUREMENT.sub("", self.found)
        self.advice = str(raw.get("suggested_fix") or "").strip()
        self.why = str(raw.get("explanation") or raw.get("description") or "").strip()
        # The audit also writes notes here as HTML comments; those are not the site's markup.
        self.html = re.sub(r"<!--.*?-->", "", str(raw.get("problematic_html") or ""), flags=re.S).strip()

        pages = raw.get("affected_pages") if isinstance(raw.get("affected_pages"), list) else []
        self.pages = [p for p in pages if isinstance(p, str) and p.strip()]
        if not self.pages and raw.get("page_url"):
            self.pages = [str(raw["page_url"])]
        self.page = str(raw.get("page_url") or "") or (self.pages[0] if self.pages else site.url)

        self.links = []
        for item in raw.get("affected_links") or []:
            url = item if isinstance(item, str) else (item or {}).get("url", "")
            if url:
                self.links.append((str(url), "" if isinstance(item, str) else str(item.get("type") or "")))

    def each_page(self, build) -> str:
        """One block per page, labelled when there is more than one."""
        pages = self.pages[:MAX_PAGES] or [self.page]
        if len(pages) == 1:
            return build(pages[0])
        # "--" is not allowed inside an HTML comment.
        return "\n\n".join(f"<!-- {p.replace('--', '%2D%2D')} -->\n{build(p)}" for p in pages)

    def link_list(self, limit: int = 8) -> str:
        rows = [f"   - {url}{f' ({kind})' if kind else ''}" for url, kind in self.links[:limit]]
        if len(self.links) > limit:
            rows.append(f"   - and {len(self.links) - limit} more (see SEO issues)")
        return "\n".join(rows)


def _code(fix_type, where, after, description, before="", needs_input=None):
    return {
        "kind": "code", "fix_type": fix_type, "where": where, "before": before, "after": after,
        "description": description,
        "needs_input": bool(PLACEHOLDER.search(after)) if needs_input is None else needs_input,
    }


def _todo(fix_type, description, *lines, before=""):
    return {
        "kind": "steps", "fix_type": fix_type, "where": "", "before": before,
        "after": _steps(*lines), "description": description, "needs_input": False,
    }


# ---------------------------------------------------------------- titles and text

def _title_tag(value: str) -> str:
    return f"<title>{_text(value)}</title>"


def _page_titles(issue: _Issue) -> str:
    if not any(issue.site.title(p) for p in issue.pages):
        return "\n".join(_elements(issue.html, "title"))
    return issue.each_page(lambda p: _title_tag(issue.site.title(p)))


def _title_long(issue):
    def build(page):
        full = issue.site.title(page) or unescape(re.sub(r"<[^>]+>", "", "".join(_elements(issue.html, "title")[:1]))) or issue.value
        return _title_tag(_shorten(full, 60))

    return _code("Page title", HEAD, issue.each_page(build),
                 "A shorter title made from your own words, so Google does not cut it off. Check it still says what the page is about.",
                 before=_page_titles(issue))


def _title_write(issue):
    def build(page):
        topic, brand = issue.site.topic(page), issue.site.brand
        if "short" in issue.title.lower():
            current = issue.site.title(page) or issue.value
            return _title_tag(f"[Main topic of this page] | {current}")
        if topic and "missing" in issue.title.lower():
            return _title_tag(f"{topic} | {brand}")
        return _title_tag(f"[What is different about this page: {_page_label(page)}] | {brand}")

    return _code("Page title", HEAD, issue.each_page(build),
                 "Each page needs its own clear title of about 30 to 60 characters. Replace the text in [brackets].",
                 before=_page_titles(issue))


def _title_multiple(issue):
    found = _elements(issue.html, "title")
    if not found:
        return _todo("Page title", issue.why, "Open the page's HTML and search for <title>.",
                     "Keep the one that describes this page best.", "Delete the other <title> tags.")
    return _code("Page title", HEAD, found[0], "Keep one title and delete the others. Keep a different one if it describes the page better.",
                 before="\n".join(found))


def _descriptions(issue) -> list[str]:
    return [d for d in (_get(t, "content").strip() for t in _tags(issue.html, "meta")) if d]


def _usable_description(issue) -> str:
    """A good description the page already has, when it carries more than one."""
    good = [d for d in _descriptions(issue) if 70 <= len(d) <= 170]
    return max(good, key=len) if good else ""


def _meta_description(issue):
    lower, good = issue.title.lower(), _usable_description(issue)
    before = "\n".join(t for t in _tags(issue.html, "meta")) or issue.each_page(
        lambda p: _meta("description", issue.site.page(p).get("meta_description"))
        if issue.site.page(p).get("meta_description") else "<!-- no meta description -->"
    )

    if "multiple" in lower:
        keep = good or max(_descriptions(issue) or [""], key=len)
        if keep:
            return _code("Meta description", HEAD, _meta("description", keep),
                         "Keep only this one and delete the other description tags. Search engines should see one description per page.",
                         before=before)
        return _todo("Meta description", issue.why, "Open the page's HTML and search for name=\"description\".",
                     "Keep the best one.", "Delete the others.")

    if "long" in lower:
        def short(page):
            full = issue.site.page(page).get("meta_description") or "".join(_descriptions(issue)[:1]) or issue.value
            sentences = re.match(r"(.{70,154}?[.!?])(?=\s)(?!.{0,80}?[.!?]\s)", str(full))
            return _meta("description", sentences.group(1) if sentences else _shorten(str(full), 155))
        return _code("Meta description", HEAD, issue.each_page(short),
                     "Your own description, shortened so Google shows all of it. Check that it still reads well.", before=before)

    def write(page):
        if good and _key(page) == _key(issue.page):
            return _meta("description", good)
        about = issue.site.topic(page) or _page_label(page)
        return _meta("description", f"[Describe this page ({about}) in 70 to 155 characters: what it offers and who it is for]")

    description = "Every page needs its own description. Replace the text in [brackets]; it is the text people read in Google."
    if good and "duplicate" not in lower:
        description = "This page already has a good description, so it is reused below. Delete the short one. Replace the text in [brackets] for other pages."
    return _code("Meta description", HEAD, issue.each_page(write), description, before=before)


# ---------------------------------------------------------------- headings

def _h1_missing(issue):
    def build(page):
        return f"<h1>{_text(issue.site.topic(page) or '[Main heading of this page]')}</h1>"

    return _code("Heading", "At the top of the page's main content", issue.each_page(build),
                 "Add one main heading to each page. The text comes from your page titles, so change it if another wording fits better.")


def _h1_multiple(issue):
    found = _elements(issue.html, "h1")
    if len(found) < 2:
        return _todo("Heading", issue.why, "Keep the <h1> that names the topic of the page.",
                     "Change every other <h1>…</h1> on the page to <h2>…</h2>.",
                     "If your design uses h1 styles, give the h2 the same CSS class so it looks the same.")
    changed = [re.sub(r"</h1", "</h2", re.sub(r"^<h1", "<h2", h, flags=re.I), flags=re.I) for h in found[1:]]
    return _code("Heading", BODY, "\n".join([found[0], *changed]), "Keep the first main heading and change the others to <h2>.",
                 before="\n".join(found))


def _heading_order(issue):
    jumps = list(dict.fromkeys(re.findall(r"H(\d)\s*->\s*H(\d)", issue.found, flags=re.I)))
    return _todo("Heading", "Headings should go down one level at a time, like a table of contents.",
                 *(f"Find the <h{b}> that comes straight after an <h{a}> and change it to <h{int(a) + 1}> (opening and closing tag)." for a, b in jumps),
                 "Keep the look the same by moving the old heading's style to a CSS class.", before=issue.found)


def _heading_empty(issue):
    return _todo("Heading", issue.why, "Search the page's HTML for heading tags with nothing inside, for example <h2></h2>.",
                 "Delete the tag, or write a real heading in it.",
                 "If it is only there for spacing, use CSS margin instead.", before=issue.found)


# ---------------------------------------------------------------- links and images

def _broken_links(issue):
    broken = {_key(u) for u, _ in issue.links}
    anchors = [a for a in _elements(issue.html, "a") if not broken or _key(urljoin(issue.page, _get(a, "href"))) in broken]
    internal = "internal" in issue.title.lower()
    if not anchors:
        return _todo("Link", "These addresses do not open.", f"Find these links on your website:\n{issue.link_list()}",
                     "Change each one to an address that works, or delete the link.",
                     "Open the new address in a browser to check it.", before=issue.found)
    guessed, fixed = False, []
    for anchor in anchors:
        match = issue.site.closest(urljoin(issue.page, _get(anchor, "href"))) if internal else ""
        guessed = guessed or bool(match)
        fixed.append(_set(anchor, "href", match or "[Correct address, or delete this link]"))
    description = ("The closest working page on your site is filled in. Check that it is the right one before you use it."
                   if guessed else "This address does not open. Put in the right address, or delete the whole link.")
    return _code("Link", BODY, "\n".join(fixed), description, before="\n".join(anchors), needs_input=True)


def _redirecting_links(issue):
    return _todo("Link", "These links work, but send visitors through an extra step first.",
                 f"Open each link and copy the final address from the browser:\n{issue.link_list()}",
                 "Use that final address in your page's HTML instead of the old one.",
                 "Leave advertising and tracking links as they are. They redirect on purpose.", before=issue.found)


def _empty_links(issue):
    anchors = _elements(issue.html, "a")

    def label(anchor):
        visible = " ".join(unescape(re.sub(r"<[^>]+>", "", anchor)).split())
        if visible:
            return f"Page {visible}" if visible.isdigit() else visible
        return _link_label(urljoin(issue.page, _get(anchor, "href")))

    if not anchors:
        anchors = [f'<a href="{_attr(u)}"></a>' for u, _ in issue.links[:6]]
        if not anchors:
            return _advice(issue)
    return _code("Link", BODY, "\n".join(_set(a, "aria-label", label(a)) for a in anchors),
                 "Icon links have no words, so Google and screen readers cannot tell where they go. The aria-label gives each one a name."
                 + (f" {len(issue.links) - len(anchors)} more links need the same change; see SEO issues." if len(issue.links) > len(anchors) else ""),
                 before="\n".join(anchors))


def _images(issue) -> list[str]:
    return _tags(issue.html, "img") or [f'<img src="{_attr(u)}">' for u, _ in issue.links[:4]]


def _alt_missing(issue):
    images = _images(issue)
    if not images:
        return _advice(issue)
    return _code("Image", BODY, "\n".join(_set(i, "alt", _alt_for(_get(i, "src"))) for i in images),
                 'Say what each picture shows. Suggestions come from the file names, so check them. Use alt="" for pictures that are only decoration.',
                 before="\n".join(images), needs_input=True)


def _image_size(issue):
    images = _images(issue)
    if not images:
        return _advice(issue)

    def sized(tag):
        for name in ("width", "height"):
            if not _get(tag, name):
                tag = _set(tag, name, f"[Image {name}]")
        return tag

    return _code("Image", BODY, "\n".join(sized(i) for i in images),
                 "Add the real pixel size of each picture (numbers only, for example 640) so the page does not jump while loading."
                 + (f" {len(issue.links) - len(images)} or more other images need this too; see SEO issues." if len(issue.links) > len(images) else ""),
                 before="\n".join(images))


def _image_broken(issue):
    images = _images(issue)
    return _code("Image", BODY, "\n".join(_set(i, "src", "[Address of a working image]") for i in images),
                 "These image files do not open. Upload the file again, use another image, or delete the tag.",
                 before="\n".join(images)) if images else _advice(issue)


def _image_webp(issue):
    sources = [u for u, _ in issue.links
               if re.search(r"\.(png|jpe?g)$", urlparse(u).path, re.I) and "favicon" not in u.lower()][:4]
    if not sources:
        return _todo("Image", "These images could be smaller.", "Convert your large PNG and JPG pictures to WebP.",
                     "Leave favicons and tiny icons as they are.", before=issue.found)

    def picture(src):
        parsed = urlparse(src)
        webp = parsed._replace(path=re.sub(r"\.\w+$", ".webp", parsed.path)).geturl()
        return f'<picture>\n  <source srcset="{_attr(webp)}" type="image/webp">\n  <img src="{_attr(src)}" alt="[What this image shows]">\n</picture>'

    return _code("Image", BODY, "\n\n".join(picture(s) for s in sources),
                 "First convert each picture to WebP (squoosh.app is free) and upload it next to the original. Then use this code; old browsers still get the original.",
                 before="\n".join(f'<img src="{_attr(s)}">' for s in sources))


def _image_large(issue):
    return _todo("Image", "Big pictures make the page slow, mostly on phones.",
                 f"Download these images:\n{issue.link_list()}",
                 "Make each one only as wide as it is shown on the page (1920 px is enough for a full-width banner).",
                 "Save it as WebP at about 80% quality, for example with squoosh.app (free).",
                 "Upload the new file and use its address in your page.", before=issue.found)


# ---------------------------------------------------------------- head tags

def _viewport(issue):
    return _code("Mobile", HEAD, '<meta name="viewport" content="width=device-width, initial-scale=1" />',
                 "Makes the page fit phone screens and lets visitors zoom in.", before="\n".join(_tags(issue.html, "meta")))


def _canonical(issue):
    lower = issue.title.lower()

    def build(page):
        parsed = urlparse(page)
        return f'<link rel="canonical" href="{_attr(parsed._replace(path=parsed.path or "/", fragment="").geturl())}" />'

    description = "Tells Google which address is the main one for this page."
    if "another domain" in lower:
        description = "Points the page to your own address. Skip this if you point to the other website on purpose."
    elif "multiple" in lower:
        description = "Keep only this one tag and delete the other canonical tags."
    return _code("Canonical", HEAD, issue.each_page(build), description,
                 before="\n".join(_tags(issue.html, "link")) or ("" if "missing" in lower else issue.found))


def _social_values(issue, page) -> dict:
    data = issue.site.page(page)
    description = " ".join(str(data.get("meta_description") or "").split())
    return {
        "title": issue.site.title(page) or "[Title of this page]",
        "description": description if len(description) >= 50 else "[One or two sentences about this page]",
        "image": "[Full https:// address of a 1200 x 630 image]",
        "url": page,
        "type": "website",
    }


def _open_graph(issue):
    lower = issue.title.lower()
    field = next((f for f in ("description", "image", "title", "url", "type") if f in lower), "title")
    return _code("Social sharing", HEAD,
                 issue.each_page(lambda p: _meta(f"og:{field}", _social_values(issue, p)[field], prop=True)),
                 "Used when someone shares the page on Facebook, WhatsApp or LinkedIn.",
                 before=_meta("og:image", issue.found, prop=True) if "invalid" in lower else "")


def _twitter(issue):
    missing = re.findall(r"twitter:(title|description|image)", issue.found)
    fields = list(dict.fromkeys(missing)) if "incomplete" in issue.title.lower() and missing else ["card", "title", "description", "image"]

    def build(page):
        values = {**_social_values(issue, page), "card": "summary_large_image"}
        return "\n".join(_meta(f"twitter:{f}", values[f]) for f in fields)

    return _code("Social sharing", HEAD, issue.each_page(build), "Used when someone shares the page on X (Twitter).")


def _lang(issue):
    match = re.search(r'<html lang="([A-Za-z-]+)"', issue.advice)
    return _code("Language", "The opening <html> tag of the page", f'<html lang="{match.group(1) if match else "[Language code, for example en]"}">',
                 "Tells Google and screen readers which language the page is in. Keep any other attributes that are already on the tag.",
                 before="\n".join(_tags(issue.found, "html")))


def _hreflang(issue):
    if "missing" not in issue.title.lower():
        return _todo("Language", issue.why, "Open the page's HTML and search for hreflang.",
                     "Use each language code once, with a valid code such as en, en-US, hi or x-default.",
                     "Use full addresses that start with https://.", before=issue.found)
    return _code("Language", HEAD, '<link rel="alternate" hreflang="en" href="[Full address of the English page]" />\n'
                 '<link rel="alternate" hreflang="[Other language code]" href="[Full address of that page]" />\n'
                 '<link rel="alternate" hreflang="x-default" href="[Full address of the default page]" />',
                 "Add the same lines to every language version of the page.")


def _noindex(issue):
    return _code("Indexing", HEAD, '<meta name="robots" content="index, follow" />',
                 "Only change this if you want the page in Google. Pages such as login, cart or thank-you should stay hidden.",
                 before="\n".join(_tags(issue.html, "meta")) or _meta("robots", issue.found), needs_input=True)


def _pagination(issue):
    return _code("Pagination", HEAD, '<link rel="prev" href="[Address of the previous page]" />\n<link rel="next" href="[Address of the next page]" />',
                 "Leave out prev on the first page and next on the last page.")


# ---------------------------------------------------------------- structured data

def _organization(site: _Site) -> dict:
    return {
        "@context": "https://schema.org", "@type": "Organization", "name": site.brand,
        "url": f"{_origin(site.url)}/" if _origin(site.url) else site.url,
        "logo": "[Full https:// address of your logo]",
        "sameAs": site.socials or ["[Full address of your Facebook, LinkedIn or other profile]"],
    }


def _schema_org(issue):
    return _code("Structured data", "Inside <head> of your home page", _json_ld(_organization(issue.site)),
                 "Tells Google who you are. The name and profile links come from your website, so check them.")


def _schema_local(issue):
    data = {**_organization(issue.site), "@type": "LocalBusiness", "telephone": "[Phone number with country code]",
            "address": {"@type": "PostalAddress", "streetAddress": "[Street address]", "addressLocality": "[City name]",
                        "addressRegion": "[State name]", "postalCode": "[Postal code]", "addressCountry": "[Country code, for example IN]"}}
    return _code("Structured data", "Inside <head> of your home or contact page", _json_ld(data),
                 "Only for businesses that serve local customers. Use the same name, address and phone as on Google Business Profile.")


def _schema_invalid(issue):
    lower = issue.found.lower()
    line = re.search(r"line (\d+)", lower)
    if "control character" in lower:
        cause = "There is a line break or tab inside a quoted text. Put that text on one line."
    elif "delimiter" in lower or "property name" in lower:
        cause = "A comma or quote mark is missing, or there is an extra comma before } or ]."
    elif "extra data" in lower:
        cause = "There is extra text after the last }. Put each JSON object in its own script tag."
    else:
        cause = "Check for missing commas, missing quote marks and an extra comma before } or ]."
    return _todo("Structured data", "Google ignores this block until the mistake is fixed. We cannot show the corrected code, because the audit does not save the block's text.",
                 'Search the page\'s HTML for application/ld+json.',
                 f"Go to line {line.group(1)} of that block." if line else "",
                 cause, "Test it at search.google.com/test/rich-results.", before=issue.found)


# ---------------------------------------------------------------- server and files

def _server(issue, fix_type, apache, nginx, description, before="", needs_input=None):
    if issue.site.nginx:
        return _code(fix_type, NGINX, nginx, description, before, needs_input)
    return _code(fix_type, HTACCESS, apache,
                 f"{description} This is for Apache or LiteSpeed hosting, which most shared hosts use. Keep a copy of the file first.", before, needs_input)


def _https(issue):
    return _server(issue, "Server redirect",
                   "RewriteEngine On\nRewriteCond %{HTTPS} !=on\nRewriteRule ^ https://%{HTTP_HOST}%{REQUEST_URI} [L,R=301]",
                   "# In the server block that listens on port 80\nreturn 301 https://$host$request_uri;",
                   "Install an SSL certificate first. Then this sends every visitor to the secure https:// address.", before=issue.found)


def _status_error(issue):
    status = re.search(r"\b([45]\d\d)\b", issue.found)
    code = status.group(1) if status else ""
    if code not in ("404", "410", ""):
        return _todo("Page error", "The server refused or failed to show this page." if code.startswith("4") else "The server crashed while making this page.",
                     f"Open the page in a browser: {issue.page}",
                     "Check that the page is public and that a firewall or login is not blocking it." if code.startswith("4")
                     else "Look in your hosting error log at that time. It names the file and line that failed.",
                     "Run the audit again after the fix.", before=issue.found)
    pages = [p for p in (issue.pages or [issue.page]) if not urlparse(p).query][:MAX_PAGES]
    if not pages:
        return _todo("Page error", "This page does not exist.", f"Open the page: {issue.page}",
                     "Put the page back, or remove the links that point to it.", before=issue.found)
    targets = [(re.sub(r"\s", "%20", urlparse(p).path or "/"), issue.site.closest(p) or "[Address of the best matching page]") for p in pages]
    return _server(issue, "Server redirect", "\n".join(f"Redirect 301 {a} {b}" for a, b in targets),
                   "\n".join(f"location = {a} {{ return 301 {b}; }}" for a, b in targets),
                   "This page does not exist any more. Put it back, or send visitors to the closest page with this redirect. Check that the target is right.",
                   before="\n".join(f"{p} -> {issue.found}" for p in pages), needs_input=True)


def _duplicate_urls(issue):
    index = next((m.group(1) for u, _ in issue.links if (m := re.match(r"^/(index\.(?:php|html?))$", urlparse(u).path, re.I))), "")
    if not index:
        return _todo("Duplicate address", "The same page opens at more than one address.",
                     f"Pick one address as the main one:\n{issue.link_list()}", "Use only that address in your menus and links.",
                     "Redirect (301) the other addresses to it.", before=issue.found)
    name = re.escape(index)
    return _server(issue, "Server redirect",
                   f"RewriteEngine On\nRewriteCond %{{THE_REQUEST}} \\s/+{name}[?\\s] [NC]\nRewriteRule ^{name}$ / [L,R=301]",
                   f"if ($request_uri ~* \"^/{name}(\\?|$)\") {{ return 301 /; }}",
                   f"Your home page opens at both / and /{index}. This sends everyone to /. Also change menu links from {index} to /.",
                   before="\n".join(u for u, _ in issue.links))


def _caching(issue):
    return _server(issue, "Speed",
                   '<IfModule mod_expires.c>\n  ExpiresActive On\n  ExpiresByType image/webp "access plus 1 month"\n  ExpiresByType image/png "access plus 1 month"\n'
                   '  ExpiresByType image/jpeg "access plus 1 month"\n  ExpiresByType image/svg+xml "access plus 1 month"\n  ExpiresByType font/woff2 "access plus 1 month"\n'
                   '  ExpiresByType text/css "access plus 1 week"\n  ExpiresByType application/javascript "access plus 1 week"\n</IfModule>',
                   'location ~* \\.(webp|png|jpe?g|svg|woff2)$ { expires 30d; }\nlocation ~* \\.(css|js)$ { expires 7d; }',
                   "Returning visitors load images, styles and scripts from their own browser, so pages open faster.")


def _compression(issue):
    return _server(issue, "Speed",
                   "<IfModule mod_deflate.c>\n  AddOutputFilterByType DEFLATE text/html text/css text/xml text/plain application/javascript application/json image/svg+xml\n</IfModule>",
                   "gzip on;\ngzip_types text/css text/xml text/plain application/javascript application/json image/svg+xml;",
                   "Sends smaller files, so pages open faster.")


def _robots(issue):
    origin = _origin(issue.site.url) or _origin(issue.page)
    return _code("robots.txt", "A file named robots.txt in your website's main folder",
                 f"User-agent: *\nAllow: /\n\nSitemap: {origin}/sitemap.xml",
                 "Lets search engines read your whole site and find your sitemap. Add a Disallow line for any folder you want to keep out.",
                 before="" if "missing" in issue.title.lower() else issue.found)


def _sitemap(issue):
    base, origin, urls = _host(issue.site.url), _origin(issue.site.url), []
    for page in issue.site.ok_pages:
        canonical = str(page.get("canonical") or "")
        if page.get("is_noindex") or _host(page["url"]) != base or (canonical and _key(urljoin(page["url"], canonical)) != _key(page["url"])):
            continue
        urls.append(page["url"])
    urls = list(dict.fromkeys(urls))[:MAX_SITEMAP_URLS]
    if not urls:
        return _todo("Sitemap", issue.why or "Your sitemap is not valid.",
                     "Create a sitemap with your CMS or an SEO plugin.", f"Check that {origin}/sitemap.xml opens as XML, not as a web page.",
                     "Send the address to Google in Search Console.", before=issue.found)
    body = "\n".join(f"  <url><loc>{xml_escape(u)}</loc></url>" for u in urls)
    return _code("Sitemap", "A file named sitemap.xml in your website's main folder",
                 f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{body}\n</urlset>',
                 f"Lists the {len(urls)} working page(s) found in this audit. Add any page that is missing, then send it to Google in Search Console.",
                 before="" if "missing" in issue.title.lower() else issue.found)


def _mixed_content(issue):
    urls = [u for u, _ in issue.links if u.lower().startswith("http://")]
    if not urls:
        return _advice(issue)
    return _code("Security", BODY, "\n".join("https://" + u[7:] for u in urls),
                 "Change these addresses from http:// to https://. Open each new address first to check that it works.", before="\n".join(urls))


def _render_blocking(issue):
    scripts = [s for s in _elements(issue.html, "script") if _get(s, "src") and not re.search(r"\s(defer|async)\b", s.split(">")[0], re.I)]
    icons = [l for l in _tags(issue.html, "link") if re.search(r"font|icon|animate|swiper|slick|carousel|lightbox|popup", _get(l, "href"), re.I)]
    if not scripts and not icons:
        return _todo("Speed", "The browser waits for these files before it shows the page.", f"Look at these files:\n{issue.link_list()}",
                     "Delete the ones the page does not use.", "Join the small CSS files into one.", before=issue.found)
    after = [re.sub(r"^<script\b", "<script defer", s, flags=re.I) for s in scripts]
    after += [_set(_set(l, "media", "print"), "onload", "this.media='all'") for l in icons]
    return _code("Speed", HEAD, "\n".join(after),
                 "These files load without making the visitor wait. Test the page after the change: a script that others depend on may need to stay as it was.",
                 before="\n".join(scripts + icons))


def _orphans(issue):
    pages = [p for p in issue.pages if urlparse(p).path.strip("/")][:MAX_PAGES]
    if not pages:
        return _advice(issue)
    return _code("Link", "In your menu, footer or a related page",
                 "\n".join(f'<a href="{_attr(p)}">{_text(issue.site.topic(p) or _page_label(p))}</a>' for p in pages),
                 "No page links to these pages, so Google and visitors cannot find them easily. Add a link where it makes sense.")


# ---------------------------------------------------------------- plain steps

def _advice(issue):
    """For issues with no specific rule: the audit's own advice plus the items it found."""
    sentences = [s for s in re.split(r"(?<=[a-z0-9)>][.!?])\s+(?=[A-Z])", issue.advice) if s.strip()]
    return _todo("To do", issue.why or issue.advice, *(sentences or ["Check this on your website."]),
                 f"Check these:\n{issue.link_list()}" if issue.links else "", before=issue.found)


def _fixed_steps(fix_type, *lines):
    return lambda issue: _todo(fix_type, issue.why, *lines,
                               f"The audit found these:\n{issue.link_list()}" if issue.links else "", before=issue.found)


# The first rule whose words all appear in the issue title is used.
RULES = [
    (("missing h1",), _h1_missing),
    (("multiple h1",), _h1_multiple),
    (("heading hierarchy",), _heading_order),
    (("empty heading",), _heading_empty),
    (("page title too long",), _title_long),
    (("page title too short",), _title_write),
    (("missing page title",), _title_write),
    (("duplicate page titles",), _title_write),
    (("multiple title tags",), _title_multiple),
    (("meta description",), _meta_description),
    (("temporary external link",), _fixed_steps("Link", "Open each link below in your browser.", "If it opens, do nothing. The other website was only slow.", "If it does not open after a day, change or delete the link.")),
    (("broken internal links",), _broken_links),
    (("broken external links",), _broken_links),
    (("broken official social",), _broken_links),
    (("redirecting internal links",), _redirecting_links),
    (("empty anchor text",), _empty_links),
    (("duplicate links",), _fixed_steps("Link", "Open the page and find links that repeat the same address.", "Delete the repeats inside the page text. Links in the menu and footer are fine.")),
    (("missing image alt",), _alt_missing),
    (("duplicate image alt",), _fixed_steps("Image", "Find the images that share this text.", "Write a different text for each picture that says what it shows.", "The same logo can keep the same text.")),
    (("empty image alt",), _fixed_steps("Image", 'Look at the images below. Decoration (shapes, lines, backgrounds) can keep alt="".', "For a real picture, such as a product or a person, write what it shows in the alt text.")),
    (("missing image dimensions",), _image_size),
    (("broken images",), _image_broken),
    (("webp",), _image_webp),
    (("unoptimized images",), _image_large),
    (("viewport",), _viewport),
    (("mobile usability",), _fixed_steps("Mobile", "Open the page on a phone and look for parts that go past the screen edge.", "Search the page's HTML for a fixed width, for example style=\"width:600px\".", "Change it to width:100%; max-width:600px.", "Use text of at least 16px.")),
    (("canonical",), _canonical),
    (("open graph",), _open_graph),
    (("twitter card",), _twitter),
    (("lang attribute",), _lang),
    (("hreflang",), _hreflang),
    (("noindex",), _noindex),
    (("pagination link",), _pagination),
    (("malformed json-ld",), _schema_invalid),
    (("localbusiness",), _schema_local),
    (("missing organization",), _schema_org),
    (("missing samea",), _schema_org),
    (("missing structured data",), _schema_org),
    (("non-https",), _https),
    (("http status error",), _status_error),
    (("duplicate urls",), _duplicate_urls),
    (("caching header",), _caching),
    (("compression",), _compression),
    (("robots.txt",), _robots),
    (("sitemap",), _sitemap),
    (("mixed http",), _mixed_content),
    (("render-blocking",), _render_blocking),
    (("orphan pages",), _orphans),
    (("core web vitals",), _fixed_steps("Speed", "Add width and height to your images (see the image dimensions fix).", "Make the big picture at the top of the page smaller in file size.", "Remove sections, sliders and plugins the page does not need.", "Check the result at pagespeed.web.dev.")),
    (("inline resources",), _fixed_steps("Speed", "Move large <style> and <script> blocks from the page into .css and .js files.", "Link to those files instead, so the browser can keep a copy.", "Delete code the page does not use.")),
    (("url structure",), _fixed_steps("Address", "For new pages, use short, lowercase addresses with hyphens, for example /gas-cylinder-erp.", "Leave addresses that already rank in Google as they are.", "If you do rename one, add a 301 redirect from the old address.")),
]


def _build(issue: _Issue) -> dict:
    lower = issue.title.lower()
    handler = next((h for words, h in RULES if all(w in lower for w in words)), _advice)
    return handler(issue)


def _make_fix(raw: dict, site: _Site) -> dict:
    issue = _Issue(raw, site)
    result = _build(issue)
    before = result["before"] or issue.found
    if len(issue.pages) > MAX_PAGES and "\n\n<!-- http" in result["after"]:
        result["description"] += f" The code covers the first {MAX_PAGES} of {len(issue.pages)} pages; do the rest the same way."
    return {
        "issue_title": issue.title,
        "severity": issue.severity,
        "target_pages": issue.pages[:MAX_PAGES],
        "page_count": len(issue.pages),
        **result,
        "before": before,
        # Whether "before" is the site's markup or only what the audit measured.
        "before_is_code": result["kind"] == "code" and before != issue.found,
        "status": "pending",
    }


def generate_fix(issue: dict, website_url: str = "", pages=None, report=None) -> dict:
    return _make_fix(issue, _Site(website_url, pages, report))


def generate_fixes_from_issues(issues: list[dict], website_url: str = "", pages=None, report=None) -> list[dict]:
    """One fix per issue, in the same order as the issues."""
    site = _Site(website_url, pages, report)
    return [_make_fix(issue, site) for issue in issues or [] if isinstance(issue, dict)]
