"""Puts one audit fix into the code the customer pasted and returns the whole code again.

Only the tags the fix is about are touched: PHP, template code, spacing and everything
else stay exactly as pasted. Rule based: no AI, no credits. The code is never run,
saved or sent anywhere.
"""

import re
from bisect import bisect_left, bisect_right
from html import unescape
from typing import NamedTuple
from urllib.parse import urljoin, urlparse

from app.auto_fixer.fix_generator import (
    PLACEHOLDER, _alt_for, _attr, _Issue, _key, _link_label, _make_fix, _Site, _text,
)
from app.auto_fixer.platform_guide import _php, _topic

MAX_CODE = 300_000
SHARED = "shared"
CODE = "\x01"  # stands in for PHP and template code, so it is never mistaken for HTML
PER_PAGE = {"title", "description", "canonical", "og:title", "og:description", "og:url", "twitter:title", "twitter:description"}
ONLY_ONE = PER_PAGE | {"viewport", "robots", "og:image", "og:type"}
FILES = {"robots": "robots.txt", "sitemap": "sitemap.xml", "redirect": ".htaccess", "https": ".htaccess", "rewrite": ".htaccess", "speed": ".htaccess"}

_IMAGE_FIXES = ("missing image alt", "duplicate image alt", "dimensions", "broken images", "webp")

_TAG = re.compile(r"<(/?)([A-Za-z][\w:-]*)((?:[^<>\"']++|\"[^\"]{0,20000}\"|'[^']{0,20000}'){0,200}+)>")


# ---------------------------------------------------------------- reading the pasted code

class Tag(NamedTuple):
    start: int
    end: int
    closing: bool
    name: str


def _blank(text: str, opening: str, closing: str, fill: str, needs_end: bool) -> str:
    """Hide everything between two marks; the length and the line breaks stay the same."""
    out, at = [], 0
    while (start := text.find(opening, at)) >= 0:
        end = text.find(closing, start + len(opening))
        if end < 0 and needs_end:
            break
        end = len(text) if end < 0 else end + len(closing)
        out += [text[at:start], re.sub(r"[^\n]", fill, text[start:end])]
        at = end
    return "".join(out) + text[at:]


class Page:
    """The pasted code, its tags, and the changes to make."""

    def __init__(self, code: str):
        self.code = code
        hidden = _blank(code, "<?", "?>", CODE, needs_end=False)
        for opening, closing in (("<%", "%>"), ("{!!", "!!}"), ("{{", "}}"), ("{%", "%}")):
            hidden = _blank(hidden, opening, closing, CODE, needs_end=True)
        hidden = _blank(hidden, "<!--", "-->", " ", needs_end=True)
        self.hidden = hidden.replace("=>", "=" + CODE)  # arrow functions inside JSX attributes
        self.jsx = bool(re.search(r"\bclassName=|\bexport default\b", code))
        self.tags = self._scan()
        self._closing, ahead = {}, {}
        for tag in reversed(self.tags):
            if tag.closing:
                ahead[tag.name] = tag
            else:
                self._closing[tag.start] = ahead.get(tag.name)
        self.edits, self.changes, self.notes, self.found = [], [], [], []
        self._lines = [0] + [m.end() for m in re.finditer("\n", code)]

    def _scan(self) -> list[Tag]:
        tags, at = [], 0
        while match := _TAG.search(self.hidden, at):
            closing, name = bool(match.group(1)), match.group(2)
            # <Link> and <Image> are components in JSX, not HTML tags
            tags.append(Tag(match.start(), match.end(), closing, name if self.jsx else name.lower()))
            at = match.end()
            if not closing and name.lower() in ("script", "style") and not match.group(3).endswith("/"):
                end = re.compile(rf"</{name}", re.I).search(self.hidden, at)
                at = end.start() if end else len(self.hidden)
        return tags

    def all(self, *names) -> list[Tag]:
        return [t for t in self.tags if t.name in names and not t.closing]

    def close_of(self, tag: Tag) -> Tag | None:
        return self._closing.get(tag.start)

    def inside(self, tag: Tag, raw=False) -> str:
        end = self.close_of(tag)
        return (self.code if raw else self.hidden)[tag.end:end.start] if end else CODE

    def _attribute(self, tag: Tag, name: str):
        return re.compile(rf"(?<![\w:.-]){re.escape(name)}(?![\w:.-])(?:\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s\"'>]+)))?",
                          re.I).search(self.hidden, tag.start + 1 + len(tag.name), tag.end - 1)

    def has(self, tag: Tag, name: str) -> bool:
        return bool(self._attribute(tag, name))

    def get(self, tag: Tag, name: str) -> str:
        """The value; CODE inside it means PHP or template code fills it in."""
        match = self._attribute(tag, name)
        if match and (match.group(3) or "").startswith("{"):
            return CODE  # a JSX expression
        return unescape(next((g for g in match.groups() if g is not None), "")).strip() if match else ""

    def line(self, position: int) -> int:
        return bisect_right(self._lines, position)

    # ---- changes

    def edit(self, start: int, end: int, new: str, what: str):
        self.edits.append((start, end, new))
        if what:
            self.changes.append((start, what))

    def set(self, tag: Tag, values: dict, what: str):
        """Set attributes on one tag, in one change."""
        text, insert = self.code[tag.start:tag.end], ""
        spots = []
        for name, value in values.items():
            new = f'{name}="{_attr(value)}"'
            match = self._attribute(tag, name)
            if match:
                spots.append((match.start() - tag.start, match.end() - tag.start, new))
            else:
                insert += " " + new
        if insert:
            tail = re.search(r"\s*/?>$", text)
            spots.append((tail.start(), tail.start(), insert))
        for start, end, new in sorted(spots, reverse=True):
            text = text[:start] + new + text[end:]
        self.edit(tag.start, tag.end, text, what)

    def result(self) -> dict:
        edits, out, at = sorted(self.edits, key=lambda e: (e[0], e[1])), [], 0
        starts, grown, leads = [], [0], {}
        for start, end, new in edits:
            out += [self.code[at:start], new]
            at = end
            starts.append(start)
            grown.append(grown[-1] + new.count("\n") - self.code.count("\n", start, end))
            leads.setdefault(start, len(new) - len(new.lstrip("\n")))
        changes = [{"line": self.line(position) + grown[bisect_left(starts, position)] + leads.get(position, 0), "text": what}
                   for position, what in sorted(self.changes, key=lambda c: c[0])]
        return {"code": "".join(out) + self.code[at:], "changes": changes, "notes": list(dict.fromkeys(self.notes)), "found": self.found,
                "brackets": _brackets("\n".join(new for _, _, new in edits))}


def _brackets(text: str) -> list[str]:
    """Texts the customer still has to fill in. Server flags such as [L,R=301] have no space."""
    return [b for b in dict.fromkeys(PLACEHOLDER.findall(text)) if " " in b]


# ---------------------------------------------------------------- tags in <head>

class HeadTag(NamedTuple):
    key: str     # "title", "description", "og:image", "canonical", "json:Organization", …
    value: str
    code: str    # the complete tag


def _same_head_tag(page: Page, key: str) -> list[Tag]:
    if key == "title":
        # <svg> drawings have their own <title>; those do not count
        body = next((t.start for t in page.all("body")), len(page.code))
        return [t for t in page.all("title") if t.start < body]
    if key == "canonical":
        return [t for t in page.all("link") if page.get(t, "rel").lower() == "canonical"]
    if key.startswith("link:"):
        _, rel, lang = key.split(":")
        return [t for t in page.all("link") if page.get(t, "rel").lower() == rel and page.get(t, "hreflang").lower() == lang]
    if key.startswith("json:"):
        kind = key[5:]
        return [t for t in page.all("script") if "ld+json" in page.get(t, "type") and re.search(rf'"@type"\s*:\s*\[?\s*"{kind}"', _script(page, t))]
    return [t for t in page.all("meta") if key in (page.get(t, "name").lower(), page.get(t, "property").lower())]


def _script(page: Page, tag: Tag) -> str:
    end = page.close_of(tag)
    return page.code[tag.end:end.start] if end else ""


def _head_tags(code: str) -> list[HeadTag]:
    source, out = Page(code), []
    for tag in source.all("title", "meta", "link", "script"):
        full = code[tag.start:tag.end]
        if tag.name in ("title", "script"):
            full = code[tag.start:source.close_of(tag).end]
        if tag.name == "title":
            out.append(HeadTag("title", unescape(source.inside(tag)).strip(), full))
        elif tag.name == "meta":
            out.append(HeadTag((source.get(tag, "name") or source.get(tag, "property")).lower(), source.get(tag, "content"), full))
        elif tag.name == "link":
            rel = source.get(tag, "rel").lower()
            out.append(HeadTag("canonical" if rel == "canonical" else f"link:{rel}:{source.get(tag, 'hreflang').lower()}", source.get(tag, "href"), full))
        else:
            kind = re.search(r'"@type":\s*"(\w+)"', full)
            out.append(HeadTag(f"json:{kind.group(1) if kind else ''}", "", full))
    return out


def _name(key: str) -> str:
    return {"title": "page title", "description": "meta description", "canonical": "canonical address", "viewport": "viewport tag",
            "robots": "robots tag"}.get(key, f"{key[5:]} structured data" if key.startswith("json:") else "language link" if key.startswith("link:alternate") else
                                    f"{key.split(':')[1]} link" if key.startswith("link:") else key)


def _value_of(page: Page, tag: Tag, key: str) -> str:
    if key == "title":
        return " ".join(unescape(page.inside(tag)).split())
    if key.startswith("json:"):
        return _script(page, tag)
    return page.get(tag, "href" if tag.name == "link" else "content")


def _whole(page: Page, tag: Tag) -> int:
    end = page.close_of(tag) if tag.name in ("title", "script") else None
    return end.end if end else tag.end


def _delete(page: Page, tag: Tag, key: str):
    start, end = tag.start, _whole(page, tag)
    line_start = page.code.rfind("\n", 0, start) + 1
    if not page.code[line_start:start].strip() and page.code[end:end + 1] == "\n":
        start, end = line_start, end + 1  # the tag had the line to itself
    page.edit(start, end, "", f"Deleted the extra {_name(key)}")


def _included_head(page: Page) -> str:
    names = re.findall(r"(?:include|require)(?:_once)?\b[^;\n]*?([\w./-]*(?:head|header|layout|top)[\w./-]*\.(?:php|inc|html?))", page.code, re.I)
    return names[0].lstrip("./") if names else ""


def _insert_head(page: Page, parts: list[str], what: list[str]):
    """Before </head>, or after the last head tag when only a piece of the head was pasted."""
    if not parts:
        return
    end = next((t for t in page.tags if t.closing and t.name == "head"), None)
    siblings = [t for t in page.all("title", "meta", "link") if not end or t.start < end.start]
    if not siblings or page.hidden[page.code.rfind("\n", 0, siblings[0].start) + 1:siblings[0].start].strip():
        indent = "    "
    else:
        indent = page.code[page.code.rfind("\n", 0, siblings[0].start) + 1:siblings[0].start]
    text = "\n".join(indent + line if line else line for part in parts for line in part.splitlines())
    if end:
        line_start = page.code.rfind("\n", 0, end.start) + 1
        alone = not page.code[line_start:end.start].strip()
        at, new = (line_start, text + "\n") if alone else (end.start, "\n" + text + "\n")
    elif siblings and not page.all("body"):
        at = _whole(page, siblings[-1])
        new = "\n" + text
    else:
        header = _included_head(page)
        page.notes.append(
            f"This code has no <head>. Your page loads it from {header}. Paste that file here instead and choose \"Shared header file\"."
            if header else
            "This code has no </head>, so there is no place for the tag. Paste the file that contains <head>, often called header.php, layout or index.html.")
        return
    page.edits.append((at, at, new))
    page.changes += [(at, f"Added the {w}") for w in what]


def _good_enough(issue: _Issue, key: str, value: str, wanted: str, audited: str) -> bool:
    """True when the pasted code no longer has the problem the audit found."""
    title = issue.title.lower()
    if not value:
        return False
    if value == wanted or any(w in title for w in ("missing", "incomplete")):
        return True
    if key not in ("title", "description"):
        return False
    limits = (30, 60) if key == "title" else (70, 160)
    if "long" in title:
        return len(value) <= limits[1]
    if "short" in title:
        return len(value) >= limits[0]
    if "duplicate" in title:
        return bool(audited) and value != audited
    return False


def _apply_head(page: Page, issue: _Issue, wanted: list[HeadTag], audited: dict):
    add, what = [], []
    for new in wanted:
        present = _same_head_tag(page, new.key)
        if "structured data" in issue.title.lower() and not present and "missing" in issue.title.lower() and new.key.startswith("json:Organization"):
            present = [t for t in page.all("script") if "ld+json" in page.get(t, "type")]
        value = _value_of(page, present[0], new.key) if present else ""

        if "multiple" in issue.title.lower() and new.key in ("title", "description", "canonical"):
            if len(present) > 1:
                values = [_value_of(page, t, new.key) for t in present]
                keep = values.index(new.value) if new.value in values else max(range(len(values)), key=lambda i: (bool(values[i]), -i))
                for i, tag in enumerate(present):
                    if i != keep:
                        _delete(page, tag, new.key)
                continue
            if present:
                page.notes.append(f"This code has only one {_name(new.key)}. If the audit still finds more, the other one comes from another file or a plugin.")
                continue
        if not present:
            if new.key == "robots":
                page.notes.append("There is no noindex tag in this code. It comes from another file, a plugin or the server settings.")
                continue
            # The code's own words are better than a text to fill in
            if PLACEHOLDER.search(new.value) and new.key.split(":")[-1] in ("title", "description") and ":" in new.key:
                own = next((v for t in _same_head_tag(page, new.key.split(":")[-1]) if (v := _value_of(page, t, new.key.split(":")[-1])) and CODE not in v), "")
                if own:
                    new = new._replace(value=own, code=re.sub(r'content="[^"]*"', lambda _: f'content="{_attr(own)}"', new.code))
            add.append(new.code)
            what.append(_name(new.key))
            continue
        if CODE in value and not new.key.startswith("json:"):
            shown = " ".join((page.inside(present[0], raw=True) if new.key == "title" else page.code[present[0].start:present[0].end]).split())[:120]
            page.notes.append(f"The {_name(new.key)} is already filled in by your own code ({shown}), so it was left alone. Change the text where that value is set.")
            continue
        if _good_enough(issue, new.key, value, new.value, audited.get(new.key, "")):
            page.notes.append(f"This code already has a {_name(new.key)}, so it was left as it is.")
            continue
        page.edit(present[0].start, _whole(page, present[0]), new.code, f"Changed the {_name(new.key)}")
        if new.key in ONLY_ONE:
            for extra in present[1:]:
                _delete(page, extra, new.key)
    _insert_head(page, add, what)


def _apply_shared_head(page: Page, issue: _Issue, by_page: list[tuple[str, list[HeadTag]]]):
    """One header file for every page: values that differ per page need a list in PHP."""
    common = [t for t in by_page[0][1] if t.key not in PER_PAGE]
    if common:
        _apply_head(page, issue, common, {})
    add, what = [], []
    for index, new in enumerate(by_page[0][1]):
        if new.key not in PER_PAGE:
            continue
        present = _same_head_tag(page, new.key)
        value = _value_of(page, present[0], new.key) if present else ""
        if CODE in value:
            shown = page.code[present[0].start:_whole(page, present[0])][:160]
            page.notes.append(f"The {_name(new.key)} is already filled in by your own code ({shown}). Set a different text in each page's own file.")
            continue
        if "<?" not in page.code:
            page.notes.append(f"Every page needs its own {_name(new.key)}, and this shared file has no PHP to tell the pages apart. Paste each page's own file instead.")
            continue
        variable = "$seo" + "".join(w.title() for w in re.split(r"[:_-]", new.key))
        rows = []
        for url, tags in by_page:
            path = urlparse(url).path or "/"
            for each in ((path, "/index.php") if path == "/" else (path,)):
                rows.append(f"    {_php(each)} => {_php(tags[index].value)},")
        rows = list(dict.fromkeys(rows))
        read = f"{variable}[parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH)]"
        blank = f'<?php echo htmlspecialchars({variable}Now, ENT_QUOTES, \'UTF-8\'); ?>'
        tag = re.sub(r"(<title>).*(</title>)", lambda m: m.group(1) + blank + m.group(2), new.code, flags=re.S) if new.key == "title" else \
            re.sub(r'(content|href)="[^"]*"', lambda m: f'{m.group(1)}="{blank}"', new.code)
        setup = (f"<?php\n// {_name(new.key).capitalize()} for each page. Add a line for every other page.\n{variable} = [\n" + "\n".join(rows)
                 + f"\n];\n{variable}Now = {read} ?? {_php(value)};\n?>\n")
        # Pages that are not in the list keep what they have now: the old text, or no tag at all
        code = setup + (tag if value else f"<?php if ({variable}Now !== ''): ?>\n{tag}\n<?php endif; ?>")
        if present:
            before = page.code[page.code.rfind("\n", 0, present[0].start) + 1:present[0].start]
            code = code.replace("\n", "\n" + (before if not before.strip() else ""))
            page.edit(present[0].start, _whole(page, present[0]), code, f"Changed the {_name(new.key)} to a list with one text for each page")
            for extra in present[1:]:
                _delete(page, extra, new.key)
        else:
            add.append(code)
            what.append(f"{_name(new.key)}, as a list with one text for each page")
    _insert_head(page, add, what)


# ---------------------------------------------------------------- the page itself

def _heading_text(page: Page, tag: Tag) -> str:
    return " ".join(re.sub(r"<[^>]*>", " ", page.inside(tag)).replace(CODE, "").split())[:60] or "(text from your own code)"


def _rename(page: Page, tag: Tag, new: str, what: str):
    end = page.close_of(tag)
    if not end:
        return
    page.edit(tag.start + 1, tag.start + 1 + len(tag.name), new, what)
    page.edit(end.start + 2, end.start + 2 + len(end.name), new, "")


def _headings(page: Page, issue: _Issue, url: str, shared: bool):
    title, found = issue.title.lower(), page.all("h1", "h2", "h3", "h4", "h5", "h6")
    ones = [h for h in found if h.name == "h1"]
    if "missing h1" in title:
        if ones:
            page.notes.append("This code already has a main heading (<h1>).")
        elif shared:
            page.notes.append("A main heading belongs in each page's own file, not in the shared file. Choose the page above and paste its file.")
        else:
            spot = next((t for name in ("main", "article") for t in page.all(name)), None) or next(
                (t for name in ("header", "nav") for t in page.tags if t.closing and t.name == name), None) or next(iter(page.all("body")), None)
            if not spot:
                page.notes.append("This code has no <main>, <header> or <body>, so the right place is not clear. Paste the page's complete file.")
                return
            text = issue.site.topic(url) or "[Main heading of this page]"
            page.edit(spot.end, spot.end, f"\n<h1>{_text(text)}</h1>", "Added the main heading")
            page.notes.append("Check where the heading shows on the page, and move the line if another place looks better.")
    elif "multiple h1" in title:
        for tag in ones[1:]:
            _rename(page, tag, "h2", f"Changed <h1> to <h2>: {_heading_text(page, tag)}")
        if len(ones) > 1:
            page.notes.append("If the changed headings look different now, give <h2> the same CSS as before.")
    elif "hierarchy" in title:
        above = []  # (level as pasted, new level) of the headings this one sits under
        for tag in found:
            level = int(tag.name[1])
            while above and above[-1][0] >= level:
                above.pop()
            new = min(level, above[-1][1] + 1) if above else level
            above.append((level, new))
            if new != level:
                _rename(page, tag, f"h{new}", f"Changed <h{level}> to <h{new}>: {_heading_text(page, tag)}")
        if page.edits:
            page.notes.append("The changed headings may look bigger. Give them the old size in your CSS if you want the same look.")
    elif "empty heading" in title:
        for tag in found:
            end = page.close_of(tag)
            if end and not re.sub(r"<(?!img|svg|picture)[^>]*>|&nbsp;|\s", "", page.hidden[tag.end:end.start]):
                page.edit(tag.start, end.end, "", f"Deleted an empty <{tag.name}>")


def _links(page: Page, issue: _Issue, url: str):
    title, anchors = issue.title.lower(), page.all("a")
    if "empty anchor" in title:
        for tag in anchors:
            inside = page.inside(tag)
            visible = re.sub(r"<[^>]*>|&nbsp;", "", inside)
            if visible.strip() or re.search(r"<img\b[^>]*\balt\s*=\s*[\"'][^\"']", inside) or page.has(tag, "aria-label") or page.has(tag, "aria-labelledby"):
                continue
            href = page.get(tag, "href")
            label = _link_label(urljoin(url, href)) if href and CODE not in href and not href.startswith("#") else "[Where this link goes]"
            page.set(tag, {"aria-label": label}, f"Named the link: {label}")
        return
    broken = {_key(u) for u, _ in issue.links}
    for tag in anchors:
        href = page.get(tag, "href")
        if not href or CODE in href or _key(urljoin(url, href)) not in broken:
            continue
        match = issue.site.closest(urljoin(url, href)) if "internal" in title else ""
        page.set(tag, {"href": match or "[Correct address, or delete this link]"}, f"Broken link {href}" + (f" now goes to {match}" if match else " needs the correct address"))
        if match:
            page.notes.append("The closest working page was filled in. Check that it is the right one.")


def _same_image(page: Page, tag: Tag, url: str, links: set) -> bool:
    src = page.get(tag, "src")
    return bool(src) and CODE not in src and _key(urljoin(url, src)) in links


def _images(page: Page, issue: _Issue, url: str, sizes: dict) -> list[str]:
    """Returns the images whose size the browser should measure."""
    title, images, listed = issue.title.lower(), page.all("img"), {_key(u) for u, _ in issue.links}
    measure = []
    if "missing image alt" in title:
        for tag in images:
            if not page.has(tag, "alt"):
                src = page.get(tag, "src")
                alt = _alt_for(src) if src and CODE not in src else "[What this image shows]"
                page.set(tag, {"alt": alt}, f"Added alt text: {alt}")
        page.notes.append('Suggestions come from the file names, so check them. Use alt="" for pictures that are only decoration.')
    elif "duplicate image alt" in title:
        seen = {}
        for tag in images:
            alt = page.get(tag, "alt")
            if alt and CODE not in alt and "logo" not in alt.lower():  # a logo may repeat
                seen.setdefault(alt.lower(), []).append(tag)
        for same in seen.values():
            if len({page.get(t, "src") for t in same}) < 2:
                continue
            for tag in same:
                src, old = page.get(tag, "src"), page.get(tag, "alt")
                alt = _alt_for(src) if src and CODE not in src else "[What this image shows]"
                if alt != old:
                    page.set(tag, {"alt": alt}, f"Changed alt text \"{old}\" to: {alt}")
        if page.edits:
            page.notes.append('Suggestions come from the file names, so check them. Use alt="" for pictures that are only decoration.')
    elif "dimensions" in title:
        for tag in images:
            missing = [n for n in ("width", "height") if not page.has(tag, n)]
            if not missing:
                continue
            src = page.get(tag, "src")
            address = urljoin(url, src) if src and CODE not in src and not src.startswith("data:") else ""
            size = sizes.get(address)
            if address and address not in sizes:
                measure.append(address)
            values = dict(zip(("width", "height"), size)) if size else {"width": "[Image width]", "height": "[Image height]"}
            if size and len(missing) == 1:
                # Only one is set: work the other out so the picture keeps its shape
                other = "height" if missing == ["width"] else "width"
                given = page.get(tag, other)
                if not given.isdigit():
                    values = {missing[0]: f"[Image {missing[0]}]"}
                else:
                    index = ("width", "height").index(missing[0])
                    values = {missing[0]: round(int(given) * size[index] / size[1 - index])}
            name = urlparse(src).path.split("/")[-1] if address else "an image from your code"
            page.set(tag, {n: str(values[n]) for n in missing}, f"Added the size of {name}")
        if page.edits:
            page.notes.append("If a picture looks stretched, add this to your CSS: img { max-width: 100%; height: auto; }")
    elif "broken images" in title:
        for tag in images:
            if _same_image(page, tag, url, listed):
                page.set(tag, {"src": "[Address of a working image]"}, f"Broken image {page.get(tag, 'src')} needs a working address")
    elif "webp" in title:
        pictures = [(t.start, (page.close_of(t) or t).start) for t in page.all("picture")]
        starts = [start for start, _ in pictures]
        for tag in images:
            src = page.get(tag, "src")
            around = bisect_left(starts, tag.start) - 1
            if (around >= 0 and tag.start < pictures[around][1]) or not re.search(r"\.(png|jpe?g)(\?|$)", src, re.I) or not _same_image(page, tag, url, listed):
                continue
            webp = re.sub(r"\.(png|jpe?g)(?=\?|$)", ".webp", src, flags=re.I)
            original = page.code[tag.start:tag.end]
            attribute = "srcSet" if page.jsx else "srcset"
            page.edit(tag.start, tag.end, f'<picture><source {attribute}="{_attr(webp)}" type="image/webp">{original}</picture>'.replace('webp">', 'webp" />' if page.jsx else 'webp">'),
                      f"Added a WebP version: {webp}")
        if page.edits:
            page.notes.append("Upload the .webp files first, next to the old pictures. Without them the pictures do not show. squoosh.app converts them for free.")
    return measure


def _assets(page: Page, issue: _Issue, fix: dict, url: str):
    before = Page(fix.get("before") or "")
    listed = {_key(urljoin(issue.page, before.get(t, "src") or before.get(t, "href"))) for t in before.all("script", "link")}
    listed |= {_key(u) for u, _ in issue.links}
    for tag in page.all("script", "link"):
        address = page.get(tag, "src" if tag.name == "script" else "href")
        if not address or CODE in address or _key(urljoin(url, address)) not in listed:
            continue
        name = urlparse(address).path.split("/")[-1]
        if tag.name == "script":
            if not page.has(tag, "defer") and not page.has(tag, "async") and page.get(tag, "type") != "module":
                page.edit(tag.start + 7, tag.start + 7, " defer", f"{name} no longer holds up the page")
        elif "stylesheet" in page.get(tag, "rel") and not page.jsx and not page.has(tag, "onload") and not page.has(tag, "media") \
                and re.search(r"font|icon|animate|swiper|slick|carousel|lightbox|popup", address, re.I):
            page.set(tag, {"media": "print", "onload": "this.media='all'"}, f"{name} no longer holds up the page")
    if page.edits:
        page.notes.append("Test the page after this change. If a menu or slider stops working, take \"defer\" off that script again.")


def _language(page: Page, fix: dict):
    lang = re.search(r'lang="([^"]+)"', fix["after"])
    tag = next(iter(page.all("html")), None)
    if not tag:
        header = _included_head(page)
        page.notes.append(f"This code has no <html> tag. Paste {header or 'the file that contains <html>, often header.php or the layout'} instead.")
    elif page.get(tag, "lang"):
        page.notes.append("The <html> tag already has a language.")
    elif lang:
        page.set(tag, {"lang": lang.group(1)}, f"Set the language to {lang.group(1)}")


def _mixed(page: Page, issue: _Issue):
    for address in dict.fromkeys(u for u, _ in issue.links if u.lower().startswith("http://")):
        for match in re.finditer(re.escape(address) + r"(?![\w/.-])", page.code):
            page.edit(match.start(), match.start() + 7, "https://", f"Changed to https: {address[7:]}")


def _orphans(page: Page, fix: dict, url: str):
    links = Page(fix["after"])
    have = {_key(urljoin(url, page.get(t, "href"))) for t in page.all("a")}
    missing = [links.code[t.start:links.close_of(t).end] for t in links.all("a") if _key(links.get(t, "href")) not in have]
    if not missing:
        page.notes.append("This code already links to these pages.")
        return
    end = next((t for name in ("footer", "main", "body") for t in page.tags if t.closing and t.name == name), None)
    if not end:
        page.notes.append("This code has no </footer>, </main> or </body>. Paste your footer file or the complete page.")
        return
    page.edit(end.start, end.start, "\n".join(missing) + "\n", f"Added {len(missing)} link(s)")
    page.notes.append("Move the links into your menu or footer list if they fit better there.")


def _locate(page: Page, issue: _Issue):
    """For issues nobody can solve for the customer: show the lines to look at."""
    lines = page.code.splitlines()
    for address, _ in issue.links:
        path = urlparse(address).path
        needle = path.lstrip("/") if len(path.strip("/")) > 2 else address
        for match in list(re.finditer(re.escape(needle), page.code))[:5]:
            number = page.line(match.start())
            if len(page.found) < 30 and all(f["line"] != number for f in page.found):
                text = lines[number - 1].strip()
                page.found.append({"line": number, "text": text[:200]})
    page.found.sort(key=lambda f: f["line"])


# ---------------------------------------------------------------- complete files

def _file_result(code: str, what: str, *notes) -> dict:
    return {"code": code, "changes": [{"line": 1, "text": what}] if what else [], "notes": [n for n in notes if n], "found": [],
            "brackets": _brackets(code) if what else []}


def _patch_file(topic: str, pasted: str, after: str) -> dict:
    current = pasted.strip()
    if not current:
        return _file_result(after + "\n", "New file, ready to save")
    if re.search(r"<html|<!doctype html|<body|<\?php", current, re.I):
        return _file_result(pasted, "", f"This is a web page, not your {FILES[topic]} file. Paste that file, or leave the box empty if you do not have one.")
    if topic == "robots":
        lines, changed = current.splitlines(), []
        # "Disallow: /" under "User-agent: *" hides the whole website
        everyone = False
        for i, line in enumerate(lines):
            name, _, value = (p.strip() for p in line.partition(":"))
            if name.lower() == "user-agent":
                everyone = value == "*"
            elif everyone and name.lower() == "disallow" and value == "/":
                lines[i] = "Allow: /"
                changed.append({"line": i + 1, "text": "Opened the website to search engines"})
        if not re.search(r"^\s*user-agent\s*:", current, re.I | re.M):
            lines = ["User-agent: *", "Allow: /", ""] + lines
            changed.append({"line": 1, "text": "Added the rule for all search engines"})
        if not re.search(r"^\s*sitemap\s*:", current, re.I | re.M):
            lines += ["", next(line for line in after.splitlines() if line.startswith("Sitemap:"))]
            changed.append({"line": len(lines), "text": "Added the sitemap address"})
        return {**_file_result(("\n".join(lines) + "\n") if changed else pasted, ""), "changes": sorted(changed, key=lambda c: c["line"]),
                "notes": [] if changed else ["This file is fine as it is. Check that it is uploaded to your website's main folder."]}
    if topic == "sitemap":
        have = {_key(unescape(u)) for u in re.findall(r"<loc>\s*(.*?)\s*</loc>", current, re.S)}
        end = current.rfind("</urlset>")
        if "<sitemapindex" in current:
            return _file_result(pasted, "", "This file only lists other sitemaps. Open the page sitemap it names and paste that one.")
        if end < 0:
            return _file_result(after + "\n", "This was not a page sitemap, so here is a complete new file")
        rows = [row for row in re.findall(r"  <url>.*?</url>", after, re.S) if _key(unescape(re.search(r"<loc>(.*?)</loc>", row).group(1))) not in have]
        if not rows:
            return _file_result(pasted, "", "This sitemap already lists every page the audit found.")
        return _file_result(current[:end].rstrip() + "\n" + "\n".join(rows) + "\n" + current[end:] + "\n", "") | {
            "changes": [{"line": current[:end].rstrip().count("\n") + 2, "text": f"Added {len(rows)} page(s)"}]}
    # Server rules: the new ones go first, because the first redirect that fits is used
    squash = lambda text: [" ".join(line.split()) for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]  # noqa: E731
    have = set(squash(current))
    if all(line in have for line in squash(after)):
        return _file_result(pasted, "", "These rules are already in this file.")
    if topic == "redirect":
        after = "\n".join(line for line in after.splitlines() if " ".join(line.split()) not in have)
    return _file_result(f"{after}\n\n{pasted.lstrip(chr(10))}", "Added the new rules at the top",
                        "Keep a copy of the old file. If the website shows an error after the upload, put the old file back.")


# ---------------------------------------------------------------- entry points

def paste_target(fix: dict, nginx: bool = False) -> dict:
    """What the customer should paste for this fix."""
    file = FILES.get(_topic(fix)) if fix.get("kind") == "code" else None
    if file == ".htaccess" and ("nginx" in (fix.get("where") or "").lower() or nginx):
        file = "Nginx config"
    return {"file": file or "", "pages": [] if file else (fix.get("target_pages") or [])}


def patch_code(raw_issue: dict, code: str, page_url: str = "", website_url: str = "", pages=None, report=None, sizes=None) -> dict:
    """The pasted code with this issue fixed, what changed, and what is left to do."""
    code = code.replace("\r\n", "\n").replace("\r", "\n").replace(CODE, "")
    site, shared = _Site(website_url, pages, report), page_url == SHARED
    issue = _Issue(raw_issue, site)
    url = issue.page if shared or not page_url else page_url
    own = raw_issue if shared or not page_url else {**raw_issue, "affected_pages": [page_url], "page_url": page_url}
    fix = _make_fix(own, site)
    topic, measure = _topic(fix), []

    if fix["kind"] == "code" and topic in FILES:
        return {**_patch_file(topic, code, fix["after"]), "measure": [], "kind": "file"}

    page = Page(code)
    title, head = issue.title.lower(), []
    if fix["kind"] == "code" and topic in ("seo", "canonical", "social", "schema", "noindex", "head"):
        head = _head_tags(fix["after"])
    if head:
        if shared:
            by_page = [(p, _head_tags(_make_fix({**raw_issue, "affected_pages": [p], "page_url": p}, site)["after"])) for p in (issue.pages[:50] or [issue.page])]
            _apply_shared_head(page, issue, by_page)
        else:
            _apply_head(page, issue, head, {"title": site.title(url), "description": str(site.page(url).get("meta_description") or "").strip()})
            if page.edits and page.all("head") and "</body" not in page.hidden.lower() and any(t.key in PER_PAGE for t in head):
                page.notes.append('This looks like a header file that every page uses. Then every page would get the same text. Choose "Shared header file" above and try again.')
    elif topic == "lang":
        _language(page, fix)
    elif "heading" in title or "h1" in title:
        _headings(page, issue, url, shared)
    elif "empty anchor" in title or ("broken" in title and fix["fix_type"] == "Link"):
        _links(page, issue, url)
    elif any(w in title for w in _IMAGE_FIXES):
        measure = _images(page, issue, url, sizes or {})
    elif "render-blocking" in title:
        _assets(page, issue, fix, url)
    elif "mixed http" in title:
        _mixed(page, issue)
    elif "orphan" in title and fix["kind"] == "code":
        _orphans(page, fix, url)

    if not page.edits and not page.notes:
        automatic = fix["kind"] == "code" or any(w in title for w in ("hierarchy", "empty heading", "duplicate image alt", "missing image alt", "dimensions"))
        if not automatic:
            _locate(page, issue)
        page.notes.append(
            "These lines are the ones to check. This issue needs your decision, so the code was not changed." if page.found else
            "Nothing in this code needs this fix. The issue may come from another file, such as the header, footer or a file it includes."
            if automatic else "This issue needs your decision or work outside the code, so the code was not changed. Follow the steps shown for this fix.")
    return {**page.result(), "measure": list(dict.fromkeys(measure))[:200], "kind": "page"}
