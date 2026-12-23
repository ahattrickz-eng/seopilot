"""Turns a ready-made fix into instructions for the technology the website is built with.

Every fix gets up to two methods:
  source - which file to open and the code in that platform's own syntax
  paste  - the plain values to copy, and the menu or place to paste them
A method is None when the platform does not offer it. Rule based: no AI, no credits.
"""

import json
import re
from html import escape, unescape
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from app.auto_fixer.platforms import PLATFORMS, SEO_PLUGINS, UNKNOWN

HEAD_TOPICS = {"seo", "canonical", "social", "schema", "noindex", "head"}
FILE_TOPICS = {"robots": "robots.txt", "sitemap": "sitemap.xml", "llms": "llms.txt"}
_TOPIC_BY_TYPE = {
    "Page title": "seo", "Meta description": "seo", "Heading": "content", "Link": "content", "Image": "image",
    "Mobile": "head", "Canonical": "canonical", "Social sharing": "social", "Indexing": "noindex",
    "Pagination": "head", "Structured data": "schema", "robots.txt": "robots", "Sitemap": "sitemap", "llms.txt": "llms",
}
_META_LABELS = {
    "description": "Meta description", "robots": "Robots setting", "viewport": "Viewport",
    "og:title": "Social title", "og:description": "Social description", "og:image": "Social image address",
    "og:url": "Social page address", "og:type": "Social content type", "twitter:card": "X card type",
    "twitter:title": "X title", "twitter:description": "X description", "twitter:image": "X image address",
}
_PAGE_MARK = re.compile(r"<!-- (https?://\S+) -->\n")


# ---------------------------------------------------------------- which platform

def resolve_platform(technologies: dict | None, chosen: str = "") -> dict:
    """The platform to write for: the customer's own choice, else what the audit found."""
    stack = technologies if isinstance(technologies, dict) else {}
    found = {t.get("name"): t for t in (stack.get("technologies") or []) if isinstance(t, dict)}
    detected = next((key for key, p in PLATFORMS.items() if any(name in found for name in p["tech"])), "")
    key = chosen if chosen in PLATFORMS else detected
    profile = PLATFORMS.get(key, UNKNOWN)
    plugin = next((name for name in SEO_PLUGINS if name in found), "") if key == "wordpress" else ""
    source = next((found[name] for name in PLATFORMS[detected]["tech"] if name in found), {}) if detected else {}
    return {
        "id": key, "name": profile["name"], "plugin": plugin, "profile": profile,
        "detected_id": detected, "detected_name": PLATFORMS[detected]["name"] if detected else "",
        "version": str(source.get("version") or "") if key == detected else "",
        "evidence": str(source.get("evidence") or ""),
        "chosen": chosen in PLATFORMS,
    }


def platform_view(platform: dict) -> dict:
    """What the browser needs to show and change the platform."""
    return {
        **{k: platform[k] for k in ("id", "name", "plugin", "detected_id", "detected_name", "version", "evidence", "chosen")},
        "has_source": platform["profile"]["head"] is not None or platform["profile"].get("page") is not None,
        "options": [{"id": key, "name": p["name"], "group": p["group"]} for key, p in PLATFORMS.items()],
    }


# ---------------------------------------------------------------- reading the generic fix

def _topic(fix: dict) -> str:
    kind, code = fix.get("fix_type") or "", fix.get("after") or ""
    if kind == "Language":
        return "lang" if "<html" in code else "head"
    if kind == "Server redirect":
        return "redirect" if _redirects(code) else "https" if "https://" in code else "rewrite"
    if kind == "Speed":
        if fix.get("kind") == "steps":
            return "content"
        return "assets" if re.search(r"<(script|link)\b", code) else "speed"
    return _TOPIC_BY_TYPE.get(kind, "content")


def _redirects(code: str) -> list[tuple[str, str]]:
    return (re.findall(r"^Redirect 301 (\S+) (.+)$", code, re.M)
            or re.findall(r"^location = (\S+) \{ return 301 (.+?); \}$", code, re.M))


def _blocks(fix: dict) -> list[tuple[str, str]]:
    """[(page address, code)]: the generator labels the code when it covers several pages."""
    parts = _PAGE_MARK.split(fix.get("after") or "")
    if len(parts) > 1:
        return [(parts[i].replace("%2D%2D", "--"), parts[i + 1].strip()) for i in range(1, len(parts), 2)]
    pages = fix.get("target_pages") or []
    page = "" if "home page" in (fix.get("where") or "") else (pages[0] if pages else "")
    return [(page, (fix.get("after") or "").strip())]


def _path(url: str) -> str:
    return (urlparse(url or "").path or "/")


def _parse_head(code: str) -> dict:
    soup = BeautifulSoup(code, "html.parser")
    head = {"title": None, "metas": [], "links": [], "json_ld": []}
    for tag in soup.find_all(["title", "meta", "link", "script"]):
        if tag.name == "title":
            head["title"] = tag.get_text()
        elif tag.name == "meta":
            head["metas"].append((tag.get("name") or tag.get("property") or "", tag.get("content") or "", tag.has_attr("property")))
        elif tag.name == "link":
            head["links"].append({k: " ".join(v) if isinstance(v, list) else v for k, v in tag.attrs.items()})
        elif "ld+json" in (tag.get("type") or ""):
            try:
                head["json_ld"].append(json.loads(tag.string or ""))
            except ValueError:
                pass
    return head


def _meta(head: dict, name: str) -> str | None:
    return next((content for n, content, _ in head["metas"] if n == name), None)


def _canonical(head: dict) -> str | None:
    return next((link.get("href") for link in head["links"] if link.get("rel") == "canonical"), None)


# ---------------------------------------------------------------- writing code

def _js(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def _js_object(value, indent=0) -> str:
    """A JavaScript object without quotes around plain names."""
    pad, inner = "  " * indent, "  " * (indent + 1)
    if isinstance(value, dict):
        rows = [f"{inner}{k if re.fullmatch(r'[A-Za-z_]\w*', k) else _js(k)}: {_js_object(v, indent + 1)}," for k, v in value.items()]
        return "{\n" + "\n".join(rows) + f"\n{pad}}}"
    if isinstance(value, list):
        return "[\n" + "\n".join(f"{inner}{_js_object(v, indent + 1)}," for v in value) + f"\n{pad}]"
    return _js(value)


def _php(value) -> str:
    return "'" + str(value).replace("\\", "\\\\").replace("'", "\\'") + "'"


def _indent(text: str, spaces: int) -> str:
    return "\n".join(" " * spaces + line if line else line for line in text.splitlines())


_VOID = "area|base|br|col|embed|hr|img|input|link|meta|source|track|wbr"
_JSX_NAMES = {"class": "className", "for": "htmlFor", "srcset": "srcSet", "tabindex": "tabIndex", "hreflang": "hrefLang",
              "crossorigin": "crossOrigin", "fetchpriority": "fetchPriority", "frameborder": "frameBorder",
              "allowfullscreen": "allowFullScreen", "referrerpolicy": "referrerPolicy", "maxlength": "maxLength"}


def _jsx_style(css: str) -> str:
    pairs = [part.split(":", 1) for part in css.split(";") if ":" in part]
    names = [n.strip() if n.strip().startswith("--") else re.sub(r"-([a-z])", lambda m: m.group(1).upper(), n.strip().lower()) for n, _ in pairs]
    return "{{ " + ", ".join(f"{n if n.isidentifier() else _js(n)}: {_js(v.strip())}" for n, (_, v) in zip(names, pairs)) + " }}"


def to_jsx(html: str) -> str:
    """HTML as React expects it: className, closed tags and style objects."""
    def attribute(match):
        name, raw = match.group(1), match.group(2)
        value = raw[1:-1]
        if name.lower() == "style":
            return f" style={_jsx_style(unescape(value))}"
        return f" {_JSX_NAMES.get(name.lower(), name)}={raw}"

    def tag(match):
        text = re.sub(r"\s+([A-Za-z_:][\w:.-]*)\s*=\s*(\"[^\"]*\"|'[^']*')", attribute, match.group(0))
        if re.match(rf"<(?:{_VOID})\b", text, re.I) and not text.endswith("/>"):
            text = text[:-1].rstrip() + " />"
        return text

    html = re.sub(r"<[A-Za-z][\w-]*(?:[^>\"']|\"[^\"]*\"|'[^']*')*>", tag, html)
    return re.sub(r"<!--\s*(.*?)\s*-->", r"{/* \1 */}", html, flags=re.S)


def _tags_jsx(head: dict, with_json=True) -> str:
    rows = []
    if head["title"] is not None:
        rows.append(f"<title>{_jsx_text(head['title'])}</title>")
    rows += [f"<meta {'property' if prop else 'name'}={_js_attr(n)} content={_js_attr(c)} />" for n, c, prop in head["metas"]]
    rows += ["<link " + " ".join(f"{_JSX_NAMES.get(k, k)}={_js_attr(v)}" for k, v in link.items()) + " />" for link in head["links"]]
    if with_json:
        rows += [_jsx_json_ld(data) for data in head["json_ld"]]
    return "\n".join(rows)


def _js_attr(value: str) -> str:
    return f'"{value}"' if not re.search(r'["\\&{}]', value) else "{" + _js(value) + "}"


def _jsx_text(value: str) -> str:
    return value if not re.search(r"[<>{}&]", value) else "{" + _js(value) + "}"


def _jsx_json_ld(data: dict) -> str:
    return ('<script\n  type="application/ld+json"\n  dangerouslySetInnerHTML={{ __html: JSON.stringify('
            + _js_object(data, 1) + ").replace(/</g, \"\\\\u003c\") }}\n/>")


def _head_next(head, code):
    if _meta(head, "viewport"):
        return 'export const viewport = {\n  width: "device-width",\n  initialScale: 1,\n};'
    data, leftovers = {}, {"title": None, "metas": [], "links": [], "json_ld": head["json_ld"]}
    if head["title"] is not None:
        data["title"] = head["title"]
    for name, content, prop in head["metas"]:
        if name in ("description", "robots"):
            data[name] = content
        elif name.startswith("og:"):
            key = name[3:]
            data.setdefault("openGraph", {})["images" if key == "image" else key] = [content] if key == "image" else content
        elif name.startswith("twitter:"):
            key = name[8:]
            data.setdefault("twitter", {})["images" if key == "image" else key] = [content] if key == "image" else content
        else:
            leftovers["metas"].append((name, content, prop))
    for link in head["links"]:
        if link.get("rel") == "canonical":
            data.setdefault("alternates", {})["canonical"] = link.get("href", "")
        elif link.get("hreflang"):
            data.setdefault("alternates", {}).setdefault("languages", {})[link["hreflang"]] = link.get("href", "")
        else:
            leftovers["links"].append(link)
    parts = [f"export const metadata = {_js_object(data)};"] if data else []
    extra = _tags_jsx(leftovers)
    if extra:
        parts.append("{/* Inside the page component's return, at the top */}\n" + extra)
    return "\n\n".join(parts)


def _head_unhead(head, code):
    data = {}
    if head["title"] is not None:
        data["title"] = head["title"]
    if head["metas"]:
        data["meta"] = [{"property" if prop else "name": n, "content": c} for n, c, prop in head["metas"]]
    if head["links"]:
        data["link"] = head["links"]
    body = _js_object(data)
    if head["json_ld"]:
        scripts = ",\n".join('    { type: "application/ld+json", innerHTML: JSON.stringify(' + _js_object(d, 2) + ") }" for d in head["json_ld"])
        rows = f"  script: [\n{scripts},\n  ],\n}}"
        body = ("{\n" + rows) if not data else body[:-1] + rows
    return f"// Inside <script setup>\nuseHead({body});"


def _head_remix(head, code):
    rows = [{"title": head["title"]}] if head["title"] is not None else []
    rows += [{"property" if prop else "name": n, "content": c} for n, c, prop in head["metas"]]
    rows += [{"tagName": "link", **link} for link in head["links"]]
    rows += [{"script:ld+json": data} for data in head["json_ld"]]
    return f"export const meta = () => {_js_object(rows)};"


def _head_angular(head, code):
    rows = [f"this.title.setTitle({_js(head['title'])});"] if head["title"] is not None else []
    rows += [f"this.meta.updateTag({{ {'property' if prop else 'name'}: {_js(n)}, content: {_js(c)} }});" for n, c, prop in head["metas"]]
    for link in head["links"]:
        sets = "\n".join(f"link.setAttribute({_js(k)}, {_js(v)});" for k, v in link.items())
        rows.append("{\n" + _indent("const link = document.createElement(\"link\");\n" + sets + "\ndocument.head.appendChild(link);", 2) + "\n}")
    return ('// At the top of the file\nimport { inject } from "@angular/core";\nimport { Meta, Title } from "@angular/platform-browser";\n\n'
            "// Inside the component class\nprivate title = inject(Title);\nprivate meta = inject(Meta);\n\n"
            "ngOnInit() {\n" + _indent("\n".join(rows), 2) + "\n}")


def _head_blade(head, code):
    parts, rest = [], code
    if head["title"] is not None:
        parts.append(f"@section('title', {_php(head['title'])})")
        rest = re.sub(r"<title>.*?</title>\s*", "", rest, flags=re.S | re.I)
    if rest.strip():
        # @verbatim: Blade would otherwise read "@context" and "@type" as its own commands.
        body = f"@verbatim\n{rest.strip()}\n@endverbatim" if head["json_ld"] else rest.strip()
        parts.append(f"@push('head')\n{body}\n@endpush")
    return "\n\n".join(parts)


def _head_block(head, code):
    parts, rest = [], code
    if head["title"] is not None:
        parts.append("{% block title %}" + escape(head["title"], quote=False) + "{% endblock %}")
        rest = re.sub(r"<title>.*?</title>\s*", "", rest, flags=re.S | re.I)
    if rest.strip():
        parts.append("{% block extra_head %}\n" + rest.strip() + "\n{% endblock %}")
    return "\n\n".join(parts)


def _head_rails(head, code):
    parts, rest = [], code
    if head["title"] is not None:
        # Single quotes: Ruby would run #{...} inside double quotes.
        parts.append(f"<% content_for :title, {_php(head['title'])} %>")
        rest = re.sub(r"<title>.*?</title>\s*", "", rest, flags=re.S | re.I)
    if rest.strip():
        parts.append(f"<% content_for :head do %>\n{rest.strip()}\n<% end %>")
    return "\n\n".join(parts)


def _head_razor(head, code):
    parts, rest = [], code
    if head["title"] is not None:
        parts.append('@{\n    ViewData["Title"] = ' + _js(head["title"]) + ";\n}")
        rest = re.sub(r"<title>.*?</title>\s*", "", rest, flags=re.S | re.I)
    if rest.strip():
        # "@" starts C# code in Razor, so it is doubled in plain markup.
        parts.append("@section Head {\n" + rest.strip().replace("@", "@@") + "\n}")
    return "\n\n".join(parts)


def _head_frontmatter(head, code):
    rows = []
    if head["title"] is not None:
        rows.append(f"title: {_js(head['title'])}")
    if _meta(head, "description") is not None:
        rows.append(f"description: {_js(_meta(head, 'description'))}")
    return "---\n" + "\n".join(rows) + "\n---" if rows else code


_HEAD_WRITERS = {
    "html": lambda head, code: code,
    "next": _head_next,
    "unhead": _head_unhead,
    "remix": _head_remix,
    "react": lambda head, code: _tags_jsx(head),
    "gatsby": lambda head, code: "export const Head = () => (\n  <>\n" + _indent(_tags_jsx(head), 4) + "\n  </>\n);",
    "svelte": lambda head, code: f"<svelte:head>\n{_indent(code, 2)}\n</svelte:head>",
    "angular": _head_angular,
    "blade": _head_blade,
    "block": _head_block,
    "rails": _head_rails,
    "razor": _head_razor,
    "frontmatter": _head_frontmatter,
}

# What the shared layout needs once, so the per-page code above shows up.
_LAYOUT_STEPS = {
    "unhead": "Nuxt has useHead built in. In plain Vue, install @unhead/vue first and import useHead from it.",
    "react": "React 19: put these tags anywhere in the component's return. Older React: install react-helmet-async and put them inside <Helmet>.",
    "blade": "Once only, in the layout's <head>: <title>@yield('title')</title> and @stack('head').",
    "block": "Once only, in the base template's <head>: <title>{% block title %}{% endblock %}</title> and {% block extra_head %}{% endblock %}.",
    "rails": "Once only, in the layout's <head>: <title><%= yield :title %></title> and <%= yield :head %>.",
    "razor": "Once only, in _Layout.cshtml's <head>: <title>@ViewData[\"Title\"]</title> and @await RenderSectionAsync(\"Head\", required: false).",
    "frontmatter": "Put these lines at the very top of the file. If it already starts with ---, change the values there instead.",
}


# ---------------------------------------------------------------- WordPress and Shopify

_WP_PATH = "trailingslashit( wp_parse_url( $_SERVER['REQUEST_URI'], PHP_URL_PATH ) )"


def _wp_key(page: str) -> str:
    return _php(_path(page).rstrip("/") + "/")


def _wp_filter(hook: str, values: list[tuple[str, str]]) -> str:
    rows = "\n".join(f"        {_wp_key(page)} => {_php(value)}," for page, value in values)
    return (f"add_filter( {_php(hook)}, function ( $value ) {{\n    $pages = array(\n{rows}\n    );\n"
            f"    $path = {_WP_PATH};\n    return isset( $pages[ $path ] ) ? $pages[ $path ] : $value;\n}}, 20 );")


def _wp_head(blocks: list[tuple[str, str]]) -> str:
    parts = []
    for page, code in blocks:
        parts.append(f"    if ( {_wp_key(page)} === $path ) {{\n        ?>\n{code}\n        <?php\n    }}")
    return f"add_action( 'wp_head', function () {{\n    $path = {_WP_PATH};\n" + "\n".join(parts) + "\n} );"


def _wordpress_code(topic: str, blocks, heads, plugin: str) -> str | None:
    if topic in ("seo", "canonical"):
        filters = SEO_PLUGINS[plugin]["filters"] if plugin else {"title": "pre_get_document_title", "canonical": "get_canonical_url"}
        parts = []
        for name, read in (("title", lambda h: h["title"]), ("description", lambda h: _meta(h, "description")), ("canonical", _canonical)):
            values = [(page, read(h)) for page, h in heads if read(h) is not None]
            if not values:
                continue
            if name in filters:
                parts.append(_wp_filter(filters[name], values))
            elif plugin:
                return None  # a second tag next to the plugin's own would be a new issue
            else:
                parts.append(_wp_head(blocks))
        return "\n\n".join(parts) or None
    if plugin and topic in ("social", "noindex"):
        return None
    if any(_meta(h, "viewport") for _, h in heads):
        return "add_action( 'wp_head', function () {\n    ?>\n" + blocks[0][1] + "\n    <?php\n}, 1 );"
    return _wp_head(blocks)


def _liquid_code(blocks, heads) -> str:
    if any(_meta(h, "viewport") for _, h in heads):
        return blocks[0][1]
    return "\n".join(f"{{% if request.path == {_js(_path(page))} %}}\n{code}\n{{% endif %}}" for page, code in blocks)


# ---------------------------------------------------------------- redirects

def _redirect_code(key: str, pairs: list[tuple[str, str]], original: str) -> tuple[str, str]:
    """(file, code) to send old addresses to new ones on this platform."""
    def local(target):
        parsed = urlparse(target)
        return (parsed.path or "/") if parsed.scheme else target

    if key == "nextjs":
        rows = "\n".join(f"      {{ source: {_js(a)}, destination: {_js(b)}, permanent: true }}," for a, b in pairs)
        return "next.config.js (inside the config object)", f"async redirects() {{\n  return [\n{rows.replace('      ', '    ')}\n  ];\n}},"
    if key == "nuxt":
        rows = "\n".join(f"  {_js(a)}: {{ redirect: {{ to: {_js(b)}, statusCode: 301 }} }}," for a, b in pairs)
        return "nuxt.config.ts (inside defineNuxtConfig)", f"routeRules: {{\n{rows}\n}},"
    if key == "astro":
        return "astro.config.mjs (inside defineConfig)", "redirects: {\n" + "\n".join(f"  {_js(a)}: {_js(b)}," for a, b in pairs) + "\n},"
    if key == "sveltekit":
        rows = "\n".join(f"  {_js(a)}: {_js(b)}," for a, b in pairs)
        return "src/hooks.server.js", ('import { redirect } from "@sveltejs/kit";\n\nconst moved = {\n' + rows + "\n};\n\n"
                                       "export async function handle({ event, resolve }) {\n  const target = moved[event.url.pathname];\n"
                                       "  if (target) redirect(301, target);\n  return resolve(event);\n}")
    if key == "laravel":
        return "routes/web.php", "\n".join(f"Route::permanentRedirect({_php(a)}, {_php(b)});" for a, b in pairs)
    if key == "django":
        rows = "\n".join(f"    path({_js(a.lstrip('/'))}, RedirectView.as_view(url={_js(b)}, permanent=True))," for a, b in pairs)
        return "urls.py", f"from django.views.generic import RedirectView\n\n# Add to urlpatterns\nurlpatterns += [\n{rows}\n]"
    if key == "flask":
        rows = "\n".join(f"    {_js(a)}: {_js(b)}," for a, b in pairs)
        return "app.py", (f"from flask import redirect, request\n\nMOVED = {{\n{rows}\n}}\n\n@app.before_request\ndef send_to_new_address():\n"
                          "    if request.path in MOVED:\n        return redirect(MOVED[request.path], code=301)")
    if key == "rails":
        return "config/routes.rb", "\n".join(f"get {_php(a)}, to: redirect({_php(b)}, status: 301)" for a, b in pairs)
    if key == "express":
        return "Your server file (app.js or server.js), above the other routes", "\n".join(f"app.get({_js(a)}, (req, res) => res.redirect(301, {_js(b)}));" for a, b in pairs)
    if key == "aspnet":
        rows = "\n".join(f"    .AddRedirect({_js('^' + re.escape(a.lstrip('/')) + '$')}, {_js(b)}, 301)" for a, b in pairs)
        return "Program.cs (above app.UseStaticFiles)", f"// using Microsoft.AspNetCore.Rewrite;\napp.UseRewriter(new RewriteOptions()\n{rows});"
    if key == "angular":
        rows = "\n".join(f"{{ path: {_js(a.lstrip('/'))}, redirectTo: {_js(local(b))}, pathMatch: \"full\" }}," for a, b in pairs)
        return "src/app/app.routes.ts (inside the routes list)", rows
    return "", original


# ---------------------------------------------------------------- the two methods

def _page_file(profile: dict, page: str, template=False) -> str:
    path = re.sub(r"\.(php|html?|aspx?|jsp)$", "", _path(page).strip("/"), flags=re.I)
    if not path or path == "index":
        home = profile.get("home") or profile["page"]
        return home.replace(".component.ts", ".component.html") if template else home
    pattern = (profile.get("template") if template else None) or profile["page"]
    file = pattern.replace("{path}", path).replace("{name}", path.split("/")[-1])
    extension = re.search(r"\.(php|html?)$", _path(page), re.I)
    if extension and pattern in ("{path}.php", "{path}.html"):
        return path + extension.group(0)  # the address already names the file
    return file


def _file(name: str, code: str, replace: str = "") -> dict:
    return {"file": name, "code": code, "replace": replace}


def _head_source(platform, topic, blocks):
    key, profile = platform["id"], platform["profile"]
    heads = [(page, _parse_head(code)) for page, code in blocks]
    if key == "wordpress":
        code = _wordpress_code(topic, blocks, heads, platform["plugin"])
        return code and {"steps": ["Back up your site, then open the file at Appearance > Theme File Editor, or by FTP.",
                                   "Use a child theme, or the free WPCode plugin (PHP snippet). A theme update deletes changes made in the theme itself.",
                                   "Paste the code at the end of the file and save."],
                         "files": [_file(profile["layout"], code)]}
    if key == "shopify":
        if topic == "seo":
            return None  # theme.liquid already prints these from the search engine listing
        return {"steps": ["Online Store > Themes > three dots > Duplicate (keeps a copy).", "Then three dots > Edit code and open the file below.",
                          "Paste the code just above </head> and save."],
                "files": [_file(profile["layout"], _liquid_code(blocks, heads))]}
    if profile["head"] is None:
        return None

    # One tag for the whole website, or code a single-page app must send with its first HTML
    shared = any(_meta(h, "viewport") for _, h in heads) or (profile.get("spa") and topic == "schema")
    plain_layout = profile["head"] in ("html", "blade", "block", "rails", "svelte", "frontmatter") or profile.get("spa")
    if shared and (plain_layout or profile["head"] == "razor"):
        code = blocks[0][1].replace("@", "@@") if profile["head"] == "razor" else blocks[0][1]
        return {"steps": ["Open the shared layout file.", "Paste the code inside <head>. If the tag is already there, replace it."],
                "files": [_file(profile["layout"], code)]}
    if shared and key == "nuxt":
        return {"steps": ["Add this inside defineNuxtConfig."],
                "files": [_file(profile["layout"], 'app: {\n  head: {\n    viewport: "width=device-width, initial-scale=1",\n  },\n},')]}
    if shared and profile.get("jsx") and key != "nextjs":
        return {"steps": ["Open the shared layout file.", "Paste the code inside <head>. If the tag is already there, replace it."],
                "files": [_file(profile["layout"], _tags_jsx(heads[0][1]))]}
    writer = _HEAD_WRITERS[profile["head"]]
    supported = profile["head"] != "frontmatter" or topic == "seo"
    if not supported:
        return {"steps": ["Open the file that makes the <head> of your pages.", "Paste the code inside <head>. If it is only for one page, add a condition for that page."],
                "files": [_file(profile["layout"], "\n\n".join(code for _, code in blocks))]}
    if profile.get("group") == "CMS":
        return {"steps": ["Open the template file and find <head>.", "The template is shared by all pages, so only paste code meant for the whole website. For one page, use Copy and paste."],
                "files": [_file(profile["layout"], code) for _, code in blocks[:1]]} if topic in ("schema", "head") else None
    target = profile["layout"] if shared else None
    steps = ["Open the file for each page below. The file name is worked out from the page address, so yours may differ."
             if not shared else "Open the shared layout file."]
    if profile["head"] in _LAYOUT_STEPS:
        steps.append(_LAYOUT_STEPS[profile["head"]])
    if profile.get("php"):
        steps.append("If your pages share one header.php, set the value in the page file before the header is included, and print it in header.php.")
    if profile["head"] == "html":
        steps.append("Replace the old tag if there is one. Keep only one of each.")
    if profile["head"] == "next":
        steps.append("If the file already exports metadata, add these lines to it.")
        steps.append(profile["note"])
    return {"steps": steps, "files": [_file(target or _page_file(profile, page), writer(head, code)) for (page, code), (_, head) in zip(blocks, heads)]}


def _source(platform, topic, fix, blocks):
    key, profile, after = platform["id"], platform["profile"], fix.get("after") or ""
    if topic in HEAD_TOPICS:
        return _head_source(platform, topic, blocks)
    if topic in FILE_TOPICS:
        name = FILE_TOPICS[topic]
        if topic in profile["auto"] or profile.get("static", "") is None and key == "shopify" or "static" not in profile:
            return None
        if key == "wordpress" and topic == "sitemap":
            return None
        folder = profile["static"]
        if folder is None:  # Django and Flask have no folder that answers at the site root
            return {"steps": [f"Save the code as static/{name}.", f"Make /{name} open that file, in your Nginx config or with a small route.", f"Open /{name} in the browser to check it."],
                    "files": [_file(f"static/{name}", after)]}
        return {"steps": [f"Create or open {name} in the place below and paste the code.", "Publish your site.", f"Open /{name} in the browser to check it."],
                "files": [_file(f"{folder}/{name}" if folder else f"{name} (your website's main folder, often public_html)", after)]}
    if "static" not in profile or topic in profile["auto"]:
        return None
    if topic == "redirect":
        if key == "shopify":
            return None
        file, code = _redirect_code(key, _redirects(after), after)
        steps = []
        if not file and profile["group"] == "JavaScript frameworks":
            steps.append("This is for an Apache, LiteSpeed or Nginx server. On Vercel, Netlify or Cloudflare, add the same addresses in the host's own redirect settings instead.")
        return {"steps": steps + ["Open the file and add the code.", "Publish, then open the old address to check that it goes to the new one."],
                "files": [_file(file or fix.get("where") or "", code)]}
    if topic in ("https", "speed", "rewrite"):
        steps = ["Keep a copy of the file, then paste the code at the top."]
        if profile["group"] == "JavaScript frameworks" or key in ("django", "flask", "rails", "express", "spring"):
            steps.insert(0, "Hosts such as Vercel, Netlify and Cloudflare usually do this already. Use this code only if your own Apache, LiteSpeed or Nginx server is in front of the app.")
        if key == "aspnet":
            if topic == "https":
                return {"steps": ["Add the line in Program.cs before app.UseStaticFiles()."], "files": [_file("Program.cs", "app.UseHttpsRedirection();")]}
            if topic == "speed" and "gzip" in after.lower() or "DEFLATE" in after:
                return {"steps": ["Add the two lines in Program.cs."], "files": [_file("Program.cs", "builder.Services.AddResponseCompression(options => options.EnableForHttps = true);\n\n// After builder.Build()\napp.UseResponseCompression();")]}
            steps.insert(0, "On IIS, ask your host to do this or set it in web.config. The code below is for Apache or Nginx.")
        return {"steps": steps, "files": [_file(fix.get("where") or "", after)]}
    if topic == "lang":
        match = re.search(r'lang="([^"]+)"', after)
        lang = match.group(1) if match else "en"
        if key == "wordpress" or key == "shopify":
            return None
        if key == "nuxt":
            return {"steps": ["Add this inside defineNuxtConfig."], "files": [_file(profile["layout"], f"app: {{\n  head: {{\n    htmlAttrs: {{ lang: {_js(lang)} }},\n  }},\n}},")]}
        return {"steps": ["Open the shared layout file.", "Change the opening <html> tag. Keep its other attributes."], "files": [_file(profile["layout"], after)]}
    if topic == "assets":
        if key == "wordpress":
            return None
        if profile.get("jsx") and not profile.get("spa"):
            return {"steps": ["Load these scripts with your framework instead of a plain tag, so they do not block the page."
                              + (" In Next.js use <Script strategy=\"lazyOnload\"> from next/script." if key == "nextjs" else ""),
                              "Import CSS files only in the pages that use them."], "files": []}
        return {"steps": ["Open the shared layout file.", "Replace the old lines with these, then test the page."], "files": [_file(profile["layout"], after, fix.get("before") or "")]}

    # Text, headings, links and images in the page itself
    steps = ["Open the page's source.", "Search for the old code and replace it with the new code, then save."]
    has_before = bool(fix.get("before_is_code") and fix.get("before"))
    if not has_before:
        steps[1] = "Add the code in the right place, then save."
    if profile["group"] in ("Back-end frameworks and custom code", "JavaScript frameworks"):
        steps[0] = "Open the page's file. If the code is in a shared header or footer, change it there once."
    files = []
    for page, code in blocks:
        before = fix["before"] if has_before and len(blocks) == 1 else ""
        if profile.get("jsx"):
            code, before = to_jsx(code), to_jsx(before)
        files.append(_file(_page_file(profile, page, template=True), code, before))
    return {"steps": steps, "files": files}


def _fields(topic, fix, blocks) -> list[dict]:
    """The plain values, without any code around them."""
    fields, after = [], fix.get("after") or ""
    if fix.get("kind") == "steps" or "<picture" in after:
        return fields
    if topic in ("image", "content") and fix.get("before_is_code"):
        # Only what changes: the rest of the tag is already on the website.
        old = _fields(topic, {**fix, "after": fix["before"], "before_is_code": False}, [(page, fix["before"]) for page, _ in blocks])
        unchanged = {(f["label"], f["about"], f["value"]) for f in old}
    else:
        unchanged = set()

    def add(page, label, value, about=""):
        if value and (label, about, " ".join(str(value).split())) not in unchanged:
            fields.append({"page": page, "label": label, "value": " ".join(str(value).split()), "about": about})

    if topic == "redirect":
        for old, new in _redirects(after):
            add("", "Old address", old)
            add("", "New address", new)
    elif topic in ("seo", "canonical", "social", "noindex", "head"):
        for page, code in blocks:
            head = _parse_head(code)
            add(page, "SEO title", head["title"])
            for name, content, _ in head["metas"]:
                add(page, _META_LABELS.get(name, name), content)
            add(page, "Canonical address", _canonical(head))
    elif topic == "lang":
        match = re.search(r'lang="([^"]+)"', after)
        add("", "Language code", match.group(1) if match else "")
    elif topic in ("image", "content"):
        for page, code in blocks:
            soup = BeautifulSoup(code, "html.parser")
            for img in soup.find_all("img"):
                name = (urlparse(img.get("src") or "").path or "").split("/")[-1]
                add(page, "Alt text", img.get("alt"), name)
                add(page, "Width", img.get("width"), name)
                add(page, "Height", img.get("height"), name)
            for heading in soup.find_all(["h1", "h2", "h3"]):
                add(page, "Main heading (H1)" if heading.name == "h1" else f"Heading ({heading.name.upper()})", heading.get_text(" "))
            for link in soup.find_all("a"):
                add(page, "Link address", link.get("href"), link.get_text(" ").strip())
                add(page, "Link name (aria-label)", link.get("aria-label"), link.get("href") or "")
    return fields


_PLACE_BY_LABEL = {
    "SEO title": "between <title> and </title>", "Main heading (H1)": "between <h1> and </h1>",
    "Alt text": "in the image's alt=\"\"", "Width": "in the image's width=\"\"", "Height": "in the image's height=\"\"",
    "Heading (H2)": "between <h2> and </h2>", "Heading (H3)": "between <h3> and </h3>", "Link address": "in the link's href=\"\"",
    "Link name (aria-label)": "in the link's aria-label=\"\"", "Canonical address": "in href=\"\" of the canonical tag",
    "Language code": "in lang=\"\" of the <html> tag",
}


def _paste(platform, topic, fix, blocks):
    profile, name, after = platform["profile"], platform["name"], fix.get("after") or ""
    plugin = SEO_PLUGINS.get(platform["plugin"], {})
    fields = _fields(topic, fix, blocks)
    menu = plugin.get(topic) or profile["menu"].get(topic)
    whole_code = after if topic in ("schema", "head", "robots", "llms") and fix.get("kind") == "code" else ""

    if topic in profile["auto"]:
        return {"steps": [f"{name} does this by itself, so there is nothing to paste.",
                          "If the audit keeps finding it, check your domain is connected correctly, or ask " + name + " support."], "fields": [], "code": ""}
    if menu:
        steps = [f"Open: {menu}."]
        if plugin.get(topic):
            steps[0] = f"You use {platform['plugin']}. Open: {menu}."
        if topic == "sitemap" or topic in ("speed", "https") or fix.get("kind") == "steps":
            return {"steps": steps, "fields": [], "code": ""}
        if topic == "canonical" and platform["id"] == "webflow":
            return {"steps": steps + ["Enter your main address only, for example https://www.example.com."], "fields": [], "code": ""}
        steps.append("Copy each value below and paste it in the matching field." if fields else "Copy the code below and paste it there.")
        steps.append("Save and publish.")
        return {"steps": steps, "fields": fields, "code": "" if fields else (whole_code or after)}
    if not profile["menu"]:  # own code: paste single values into the right place
        if not fields:
            return None
        labels = [label for label in dict.fromkeys(f["label"] for f in fields)]
        places = [f"{label}: paste it {_PLACE_BY_LABEL.get(label, 'in content=&quot;&quot; of its meta tag').replace('&quot;', chr(34))}." for label in labels]
        if topic in HEAD_TOPICS or topic in ("content", "image"):
            places.append("If the tag is not there yet, use the Source code tab: it has the complete line to add.")
        if topic == "redirect":
            places = ["Use your hosting panel's redirect page (in Hostinger: Websites > Manage > Redirects; in cPanel: Domains > Redirects).", "Choose a permanent (301) redirect."]
        return {"steps": (["Open the page in your editor and find the old value."] if topic != "redirect" else []) + places + ["Save and upload the file." if topic != "redirect" else "Save, then open the old address to check it."],
                "fields": fields, "code": ""}
    if topic in ("llms", "assets", "rewrite") or not (fields or whole_code):
        return None if "static" in profile and profile["static"] is not None else {
            "steps": [f"{name} has no setting for this. Ask {name} support if it can be changed."], "fields": [], "code": ""}
    return {"steps": [f"Look in {name} for the page's SEO or advanced settings, or an app or extension that adds these fields.",
                      "Paste the values below, then save and publish."], "fields": fields, "code": "" if fields else whole_code}


def build_guide(fix: dict, platform: dict) -> dict:
    """{"recommended", "source", "paste"} for one fix on this platform."""
    topic, blocks = _topic(fix), _blocks(fix)
    paste = _paste(platform, topic, fix, blocks)
    if fix.get("kind") == "steps":
        profile = platform["profile"]
        source = None
        if profile["group"] in ("JavaScript frameworks", "Back-end frameworks and custom code"):
            shared = topic in ("speed", "assets", "schema", "head")
            page = (fix.get("target_pages") or [""])[0]
            source = {"steps": [f"Files to open: {profile['layout'] if shared else _page_file(profile, page, template=True)}."], "files": []}
    else:
        source = _source(platform, topic, fix, blocks)
    prefers_editor = platform["profile"]["group"] in ("CMS", "Website builders and shops")
    recommended = ("paste" if paste and (prefers_editor or not source) else "source") if (paste or source) else ""
    return {"recommended": recommended, "source": source, "paste": paste}


# ---------------------------------------------------------------- optimization module checks

# Their snippets show an example address or number, not a value made for this website.
_EXAMPLE_ONLY = {"canonical", "phone"}
_CHECK_TYPES = {"robots": "robots.txt", "ai_crawlers": "robots.txt", "llms_txt": "llms.txt",
                "viewport": "Mobile", "og_text": "Social sharing", "og_image": "Social sharing",
                "twitter_card": "Social sharing", "smart_banner": "Pagination"}


def guide_for_check(check: dict, platform: dict) -> dict | None:
    """The same two methods for a module check that comes with a snippet."""
    if check.get("status") not in ("fail", "warn") or not check.get("snippet") or check.get("id") in _EXAMPLE_ONLY:
        return None
    snippet = check["snippet"].strip()
    is_schema = "application/ld+json" in snippet
    return build_guide({
        "issue_title": check.get("title", ""), "kind": "code", "after": snippet, "before": "", "before_is_code": False,
        "fix_type": "Structured data" if is_schema else _CHECK_TYPES.get(check.get("id"), "Link"),
        "where": "Inside <head> of your home page" if is_schema else "", "target_pages": (check.get("sample_urls") or [])[:1],
    }, platform)


def add_guides(results: dict, platform: dict) -> dict:
    """Module results with a guide on every check that has ready-made code."""
    return {
        module_id: {**module, "checks": [{**c, "guide": guide_for_check(c, platform)} for c in module.get("checks") or []]}
        for module_id, module in (results or {}).items()
    }
