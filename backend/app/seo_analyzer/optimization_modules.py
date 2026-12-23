"""
The SEO Pilot optimization modules (SEO, GEO, AEO, AIO, LLMO, SXO, Local SEO / LSO,
Technical SEO, Entity SEO, ASO, VSO, VEO, SMO, E-E-A-T).

Each module runs a set of checks over the crawled pages and returns:
    score (0-100), grade, counts, and a list of checks. Every check that does not
    pass carries a plain-language fix, and where possible a ready-to-paste
    snippet generated from the site's own data (robots.txt lines, llms.txt,
    JSON-LD, meta tags).

Statuses: pass = 1 point, warn = 0.5, fail = 0; "info" is not scored.
"""

from __future__ import annotations

import json
import re
import statistics
from html import escape, unescape
from urllib.parse import urlparse

import httpx

from app.config.settings import settings

MODULES = [
    {"id": "seo", "short": "SEO", "name": "Search Engine Optimization",
     "description": "Classic ranking basics: titles, descriptions, headings, content depth, internal links and images."},
    {"id": "geo", "short": "GEO", "name": "Generative Engine Optimization",
     "description": "Get cited by generative search (ChatGPT search, Perplexity, Google AI Overviews)."},
    {"id": "aeo", "short": "AEO", "name": "Answer Engine Optimization",
     "description": "Win direct answers, featured snippets and voice results with question-led content."},
    {"id": "aio", "short": "AIO", "name": "Artificial Intelligence Optimization",
     "description": "Make pages easy for AI systems to parse: semantic HTML, schema, server-rendered text."},
    {"id": "llmo", "short": "LLMO", "name": "Large Language Model Optimization",
     "description": "Shape how large language models understand and describe your brand."},
    {"id": "sxo", "short": "SXO", "name": "Search Experience Optimization",
     "description": "What happens after the click: speed, mobile usability, readability and clear calls to action."},
    {"id": "local", "short": "Local SEO (LSO)", "name": "Local Search Optimization",
     "description": "Local pack and map visibility: business schema, NAP details, maps and opening hours."},
    {"id": "technical", "short": "Technical SEO", "name": "Technical Search Optimization",
     "description": "Crawlability and indexability: HTTPS, robots.txt, sitemap, status codes, redirects, canonicals."},
    {"id": "entity", "short": "Entity SEO", "name": "Entity Search Optimization",
     "description": "Help search engines recognise your brand as an entity in the knowledge graph."},
    {"id": "aso", "short": "ASO", "name": "App Store Optimization",
     "description": "Connect your website to your mobile apps and app store listings."},
    {"id": "vso", "short": "VSO", "name": "Voice Search Optimization",
     "description": "Be the answer Siri, Alexa and Google Assistant read out: spoken questions, short answers, local details."},
    {"id": "veo", "short": "VEO", "name": "Video Engine Optimization",
     "description": "Get your videos into Google and YouTube results: video schema, titles, thumbnails and captions."},
    {"id": "smo", "short": "SMO", "name": "Social Media Optimization",
     "description": "Make shared links look good and connect your social profiles: Open Graph, X cards, share buttons."},
    {"id": "eeat", "short": "E-E-A-T", "name": "Experience, Expertise, Authoritativeness, Trust",
     "description": "Show the trust signals Google's quality guidelines look for: real work, experts, policies and reviews."},
]
MODULE_IDS = [m["id"] for m in MODULES]

AI_CRAWLERS = ["GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot",
               "PerplexityBot", "Google-Extended", "CCBot", "Applebot-Extended"]
SOCIAL_DOMAINS = ("facebook.com", "instagram.com", "linkedin.com", "x.com", "twitter.com",
                  "youtube.com", "tiktok.com", "pinterest.com", "github.com", "wikipedia.org",
                  "wikidata.org", "crunchbase.com")
LOCAL_TYPES = {"localbusiness", "store", "restaurant", "dentist", "medicalclinic", "physician",
               "legalservice", "attorney", "autorepair", "realestateagent", "hotel", "lodgingbusiness",
               "professionalservice", "homeandconstructionbusiness", "healthandbeautybusiness",
               "foodestablishment", "financialservice", "automotivebusiness", "sportsactivitylocation",
               "educationalorganization", "school", "travelagency", "plumber", "electrician", "bakery",
               "cafeorcoffeeshop", "dayspa", "beautysalon", "hairsalon", "gym", "exercisegym"}
QUESTION_WORDS = ("what", "how", "why", "when", "where", "who", "which", "can", "does", "do",
                  "is", "are", "should", "will", "kya", "kaise")

# ---------------------------------------------------------------- helpers


def _check(cid, title, status, detail, fix="", urls=None, affected=None, snippet="", snippet_lang=""):
    urls = list(dict.fromkeys(urls or []))
    return {
        "id": cid,
        "title": title,
        "status": status,
        "detail": detail,
        "fix": fix if status in ("fail", "warn") else "",
        "affected": affected if affected is not None else len(urls),
        "sample_urls": urls[:8],
        "snippet": snippet if status in ("fail", "warn", "info") else "",
        "snippet_lang": snippet_lang,
    }


def _ratio_status(bad, total, warn_at=0.0, fail_at=0.3):
    """pass when the share of bad pages is <= warn_at; fail above fail_at."""
    if total == 0:
        return "info"
    share = bad / total
    if share <= warn_at:
        return "pass"
    return "fail" if share > fail_at else "warn"


def _iter_schema_nodes(items):
    stack = list(items or [])
    while stack:
        node = stack.pop()
        if isinstance(node, list):
            stack.extend(node)
        elif isinstance(node, dict):
            yield node
            if "@graph" in node:
                stack.append(node["@graph"])
            for v in node.values():
                if isinstance(v, (dict, list)):
                    stack.append(v)


def _types_of(node):
    t = node.get("@type")
    if isinstance(t, list):
        return {str(x).lower() for x in t}
    return {str(t).lower()} if t else set()


def _site_schema(pages):
    """All JSON-LD nodes from all pages, plus microdata type names."""
    nodes, types = [], set()
    for p in pages:
        for n in _iter_schema_nodes(p.get("json_ld_items")):
            nodes.append((p["url"], n))
            types |= _types_of(n)
        for t in (p.get("microdata_types") or []) + (p.get("rdfa_types") or []):
            types.add(str(t).rstrip("/").split("/")[-1].lower())
    return nodes, types


def _nodes_of_type(nodes, *wanted):
    wanted = {w.lower() for w in wanted}
    return [(u, n) for u, n in nodes if _types_of(n) & wanted]


def _html(p):
    return p.get("html") or ""


def _fetch_text(client, url):
    try:
        r = client.get(url, timeout=8)
        if r.status_code == 200:
            body = (r.text or "").strip()
            if body and "<html" not in body[:300].lower():
                return body
    except Exception:
        pass
    return ""


def _robots_groups(robots_txt):
    """Map lowercase user-agent -> list of (directive, path)."""
    groups, current, last_was_agent = {}, [], False
    for raw in robots_txt.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, val = [x.strip() for x in line.split(":", 1)]
        key = key.lower()
        if key == "user-agent":
            if not last_was_agent:
                current = []
            current.append(val.lower())
            groups.setdefault(val.lower(), [])
            last_was_agent = True
        elif key in ("allow", "disallow"):
            for agent in current:
                groups.setdefault(agent, []).append((key, val))
            last_was_agent = False
    return groups


def _bot_blocked(groups, bot):
    rules = groups.get(bot.lower())
    if rules is None:
        rules = groups.get("*", [])
    disallow_root = any(d == "disallow" and v == "/" for d, v in rules)
    allow_root = any(d == "allow" and v in ("/", "") for d, v in rules)
    return disallow_root and not allow_root


def _grade(score):
    if score is None:
        return "N/A"
    if score >= 90:
        return "A"
    if score >= 80:
        return "B"
    if score >= 65:
        return "C"
    if score >= 50:
        return "D"
    return "F"


def _score(checks):
    pts = {"pass": 1.0, "warn": 0.5, "fail": 0.0}
    scored = [pts[c["status"]] for c in checks if c["status"] in pts]
    if not scored:
        return None
    return round(sum(scored) / len(scored) * 100)


def _is_question(text):
    t = text.strip().lower()
    return bool(t) and (t.endswith("?") or t.split(" ", 1)[0] in QUESTION_WORDS)


def _question_headings(pages):
    """(all question-style H2/H3 texts, urls of the pages that have one)."""
    questions, q_pages = [], set()
    for p in pages:
        hs = p.get("headings") or {}
        for h in (hs.get("h2") or []) + (hs.get("h3") or []):
            if _is_question(h):
                questions.append(h.strip())
                q_pages.add(p["url"])
    return questions, q_pages


# ---------------------------------------------------------------- context


def _build_context(pages, meta, start_url):
    ok_pages = [p for p in pages if 200 <= int(p.get("status_code") or 0) < 300 and _html(p)]
    indexable = [p for p in ok_pages if not p.get("is_noindex")] or ok_pages
    parsed = urlparse(start_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    home = next((p for p in ok_pages if urlparse(p["url"]).path in ("", "/")), ok_pages[0] if ok_pages else {})

    extras = {"robots_txt": "", "llms_txt": "", "aasa": "", "assetlinks": ""}
    try:
        with httpx.Client(follow_redirects=True, headers={"User-Agent": settings.USER_AGENT}, timeout=8) as c:
            extras["robots_txt"] = _fetch_text(c, f"{origin}/robots.txt")
            extras["llms_txt"] = _fetch_text(c, f"{origin}/llms.txt")
            extras["aasa"] = _fetch_text(c, f"{origin}/.well-known/apple-app-site-association")
            extras["assetlinks"] = _fetch_text(c, f"{origin}/.well-known/assetlinks.json")
    except Exception:
        pass

    nodes, types = _site_schema(ok_pages)
    og = (home.get("open_graph") or {}) if home else {}
    site_name = ""
    for _, n in _nodes_of_type(nodes, "Organization", "WebSite", "LocalBusiness"):
        if n.get("name"):
            site_name = str(n["name"])
            break
    if not site_name and home:
        m = re.search(r'<meta[^>]+property=["\']og:site_name["\'][^>]+content=["\']([^"\']+)', _html(home), re.I)
        site_name = m.group(1) if m else ""
    if not site_name:
        host = (parsed.hostname or "").removeprefix("www.")
        site_name = host.split(".")[0].replace("-", " ").title() if host else "Your Brand"

    social = sorted({
        u for p in ok_pages for u in (p.get("external_links") or [])
        if any((urlparse(u).hostname or "").removeprefix("www.").endswith(d) for d in SOCIAL_DOMAINS)
    })

    return {
        "pages": ok_pages,
        "indexable": indexable,
        "all_pages": pages,
        "meta": meta or {},
        "origin": origin,
        "home": home or {},
        "is_https": parsed.scheme == "https",
        "nodes": nodes,
        "types": types,
        "site_name": site_name,
        "description": (home.get("meta_description") if home else "") or og.get("description") or "",
        "logo": og.get("image") or "",
        "social": social[:12],
        **extras,
    }


# ---------------------------------------------------------------- snippets


def _snippet_org(ctx, kind="Organization"):
    data = {
        "@context": "https://schema.org",
        "@type": kind,
        "@id": f"{ctx['origin']}/#organization",
        "name": ctx["site_name"],
        "url": ctx["origin"] + "/",
    }
    if ctx["logo"]:
        data["logo"] = ctx["logo"]
    data["sameAs"] = ctx["social"][:6] or ["https://www.linkedin.com/company/your-company"]
    if kind == "LocalBusiness":
        data.update({
            "telephone": "+91-00000-00000",
            "address": {"@type": "PostalAddress", "streetAddress": "Street", "addressLocality": "City",
                        "addressRegion": "State", "postalCode": "000000", "addressCountry": "IN"},
            "openingHoursSpecification": [{"@type": "OpeningHoursSpecification",
                                           "dayOfWeek": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
                                           "opens": "09:00", "closes": "18:00"}],
            "geo": {"@type": "GeoCoordinates", "latitude": 0.0, "longitude": 0.0},
        })
    return '<script type="application/ld+json">\n' + json.dumps(data, indent=2) + "\n</script>"


def _snippet_website(ctx):
    data = {
        "@context": "https://schema.org", "@type": "WebSite", "@id": f"{ctx['origin']}/#website",
        "name": ctx["site_name"], "url": ctx["origin"] + "/",
        "publisher": {"@id": f"{ctx['origin']}/#organization"},
    }
    return '<script type="application/ld+json">\n' + json.dumps(data, indent=2) + "\n</script>"


def _snippet_faq(questions):
    qs = questions[:5] or ["What does your company do?", "How much does it cost?"]
    data = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": "Write a 40-60 word direct answer here."}}
        for q in qs
    ]}
    return '<script type="application/ld+json">\n' + json.dumps(data, indent=2) + "\n</script>"


def _snippet_llms(ctx):
    lines = [f"# {ctx['site_name']}", "", f"> {ctx['description'] or 'One-sentence summary of what you offer and who it is for.'}", "", "## Key pages", ""]
    for p in ctx["indexable"][:15]:
        title = (p.get("title") or p["url"]).strip()
        desc = (p.get("meta_description") or "").strip()
        lines.append(f"- [{title}]({p['url']})" + (f": {desc}" if desc else ""))
    return "\n".join(lines) + "\n"


def _snippet_ai_robots():
    return "\n".join(f"User-agent: {b}\nAllow: /\n" for b in AI_CRAWLERS)


# ---------------------------------------------------------------- modules


def _mod_seo(ctx):
    pages, checks = ctx["indexable"], []
    n = len(pages)

    bad = [p["url"] for p in pages if not (30 <= len(p.get("title") or "") <= 65)]
    checks.append(_check("titles", "Title tags 30-65 characters", _ratio_status(len(bad), n, 0.05),
                         f"{n - len(bad)} of {n} pages have a well-sized title.",
                         "Write a unique title per page: primary keyword first, brand last, 30-65 characters.", bad))

    titles = {}
    for p in pages:
        if p.get("title"):
            titles.setdefault(p["title"].strip().lower(), []).append(p["url"])
    dups = [u for urls in titles.values() if len(urls) > 1 for u in urls]
    checks.append(_check("dup_titles", "Unique page titles", _ratio_status(len(dups), n, 0.0, 0.2),
                         f"{len(dups)} pages share a title with another page.",
                         "Give every page its own title that describes that page only.", dups))

    bad = [p["url"] for p in pages if not (70 <= len(p.get("meta_description") or "") <= 165)]
    checks.append(_check("descriptions", "Meta descriptions 70-165 characters", _ratio_status(len(bad), n, 0.1),
                         f"{n - len(bad)} of {n} pages have a well-sized meta description.",
                         "Add a compelling 70-165 character description with the page's main benefit and a call to action.", bad))

    bad = [p["url"] for p in pages if len((p.get("headings") or {}).get("h1") or []) != 1]
    checks.append(_check("h1", "Exactly one H1 per page", _ratio_status(len(bad), n, 0.05),
                         f"{len(bad)} pages have no H1 or several H1s.",
                         "Use one H1 that states the page topic; use H2/H3 for sections.", bad))

    bad = [p["url"] for p in pages if int(p.get("word_count") or 0) < 300]
    checks.append(_check("thin", "Content depth (300+ words)", _ratio_status(len(bad), n, 0.15, 0.5),
                         f"{len(bad)} pages have fewer than 300 words.",
                         "Expand thin pages with useful detail, examples and FAQs, or merge them into stronger pages.", bad))

    bad = [p["url"] for p in pages if len(p.get("internal_links") or []) < 3]
    checks.append(_check("internal_links", "Internal linking (3+ links per page)", _ratio_status(len(bad), n, 0.1),
                         f"{len(bad)} pages link to fewer than 3 other pages on the site.",
                         "Add contextual links to related pages using descriptive anchor text.", bad))

    imgs = [(p["url"], i) for p in pages for i in (p.get("images") or [])]
    no_alt = [u for u, i in imgs if i.get("alt") is None or not str(i.get("alt")).strip()]
    checks.append(_check("alt", "Image alt text", _ratio_status(len(no_alt), len(imgs), 0.05),
                         f"{len(imgs) - len(no_alt)} of {len(imgs)} images have alt text.",
                         "Describe each meaningful image in its alt attribute; use alt=\"\" only for decorative images.",
                         no_alt, affected=len(no_alt)))

    bad = [p["url"] for p in pages if not p.get("canonical")]
    checks.append(_check("canonical", "Canonical tags", _ratio_status(len(bad), n, 0.05),
                         f"{n - len(bad)} of {n} pages declare a canonical URL.",
                         "Add <link rel=\"canonical\" href=\"...\"> pointing to the preferred URL of each page.", bad,
                         snippet='<link rel="canonical" href="https://www.example.com/page-url/">', snippet_lang="html"))
    return checks


def _mod_geo(ctx):
    pages, checks = ctx["indexable"], []
    n = len(pages)
    robots = ctx["robots_txt"]
    groups = _robots_groups(robots) if robots else {}
    blocked = [b for b in AI_CRAWLERS if robots and _bot_blocked(groups, b)]
    checks.append(_check("ai_crawlers", "AI crawlers allowed in robots.txt",
                         "fail" if len(blocked) >= 3 else ("warn" if blocked else "pass"),
                         ("Blocked: " + ", ".join(blocked)) if blocked else "No AI search crawler is blocked.",
                         "Allow the AI crawlers you want citations from (GPTBot/OAI-SearchBot, ClaudeBot, PerplexityBot, Google-Extended).",
                         affected=len(blocked), snippet=_snippet_ai_robots(), snippet_lang="text"))

    checks.append(_check("llms_txt", "llms.txt file", "pass" if ctx["llms_txt"] else "warn",
                         "Found /llms.txt." if ctx["llms_txt"] else "No /llms.txt at the site root.",
                         "Publish /llms.txt: a Markdown summary of your site and links to your most important pages.",
                         snippet=_snippet_llms(ctx), snippet_lang="markdown"))

    stat_re = re.compile(r"\b\d+(?:[.,]\d+)?\s?(%|percent|x\b|crore|lakh|million|billion|k\b)", re.I)
    bad = [p["url"] for p in pages if int(p.get("word_count") or 0) >= 300 and not stat_re.search(p.get("main_content") or "")]
    content_pages = [p for p in pages if int(p.get("word_count") or 0) >= 300]
    checks.append(_check("statistics", "Quotable facts & statistics", _ratio_status(len(bad), len(content_pages), 0.3, 0.7),
                         f"{len(content_pages) - len(bad)} of {len(content_pages)} content pages include numbers or statistics.",
                         "Add specific, sourced figures (percentages, prices, results). Generative engines prefer citing concrete facts.", bad))

    bad = [p["url"] for p in content_pages
           if not any(not (urlparse(u).hostname or "").endswith(tuple(SOCIAL_DOMAINS)) for u in (p.get("external_links") or []))]
    checks.append(_check("citations", "Outbound citations to sources", _ratio_status(len(bad), len(content_pages), 0.4, 0.8),
                         f"{len(content_pages) - len(bad)} of {len(content_pages)} content pages cite an external source.",
                         "Link to authoritative sources (studies, official docs, standards) for the claims you make.", bad))

    bad = [p["url"] for p in pages if len((p.get("headings") or {}).get("h2") or []) < 2]
    checks.append(_check("structure", "Scannable structure (2+ H2 sections)", _ratio_status(len(bad), n, 0.2, 0.6),
                         f"{n - len(bad)} of {n} pages are split into clear H2 sections.",
                         "Break content into clearly titled sections so AI engines can lift self-contained passages.", bad))

    dated = [p for p in pages if re.search(r'(datePublished|dateModified|article:published_time|article:modified_time)', _html(p))]
    checks.append(_check("freshness", "Publish / update dates", "pass" if len(dated) >= max(1, n * 0.3) else "warn",
                         f"{len(dated)} of {n} pages expose a published or modified date.",
                         "Show and mark up datePublished/dateModified (Article schema) on articles, guides and key pages."))

    authored = [p for p in pages if re.search(r'"author"|rel=["\']author|name=["\']author', _html(p), re.I)]
    checks.append(_check("authors", "Author attribution (E-E-A-T)", "pass" if authored else "warn",
                         f"{len(authored)} pages name an author.",
                         "Credit content to real people with an author bio page and Person schema."))
    return checks


def _mod_aeo(ctx):
    pages, checks = ctx["indexable"], []
    types = ctx["types"]
    questions, q_pages = _question_headings(pages)
    checks.append(_check("question_headings", "Question-style headings",
                         "pass" if len(q_pages) >= max(1, len(pages) * 0.2) else ("warn" if q_pages else "fail"),
                         f"{len(questions)} question headings across {len(q_pages)} pages.",
                         "Phrase H2/H3s as the questions people ask (What is..., How do I...), then answer immediately below."))

    has_faq = bool(types & {"faqpage", "qapage"})
    checks.append(_check("faq_schema", "FAQPage / QAPage schema", "pass" if has_faq else "fail",
                         "FAQ schema found." if has_faq else "No FAQPage or QAPage markup found.",
                         "Add FAQPage JSON-LD on pages with questions and answers.",
                         snippet=_snippet_faq(list(dict.fromkeys(questions))), snippet_lang="html"))

    has_howto = bool(types & {"howto"})
    checks.append(_check("howto", "HowTo markup for step-by-step content", "pass" if has_howto else "info",
                         "HowTo schema found." if has_howto else "No HowTo markup (only needed for step-by-step guides).",
                         "Mark up step-by-step guides with HowTo schema."))

    listy = [p for p in pages if re.search(r"<(ol|ul|table)[\s>]", _html(p), re.I)]
    checks.append(_check("lists", "Lists & tables for snippet extraction",
                         _ratio_status(len(pages) - len(listy), len(pages), 0.4, 0.8),
                         f"{len(listy)} of {len(pages)} pages use lists or tables.",
                         "Present steps, comparisons and specs as ordered lists or tables; engines quote them directly."))

    short_desc = [p["url"] for p in pages if p.get("meta_description") and len(p["meta_description"]) > 165]
    checks.append(_check("concise", "Concise page summaries", _ratio_status(len(short_desc), len(pages), 0.1),
                         f"{len(short_desc)} pages have descriptions that are too long to serve as an answer.",
                         "Open each page with a 40-60 word direct answer and keep descriptions under 160 characters.", short_desc))

    speak = bool(types & {"speakablespecification"}) or any('"speakable"' in _html(p) for p in pages)
    checks.append(_check("speakable", "Speakable markup for voice", "pass" if speak else "info",
                         "Speakable found." if speak else "No speakable markup (optional, helps voice assistants)."))
    return checks


def _mod_aio(ctx):
    pages, checks = ctx["indexable"], []
    n = len(pages)
    types = ctx["types"]

    bad = [p["url"] for p in pages if not re.search(r"<(main|article)[\s>]", _html(p), re.I)]
    checks.append(_check("semantic", "Semantic HTML (<main>/<article>)", _ratio_status(len(bad), n, 0.1),
                         f"{n - len(bad)} of {n} pages wrap content in <main> or <article>.",
                         "Wrap primary content in <main>, posts in <article>, and navigation in <nav> so AI parsers find the real content.", bad))

    shells = [p["url"] for p in pages if int(p.get("word_count") or 0) < 80 and int(p.get("html_size_bytes") or 0) > 20000]
    checks.append(_check("ssr", "Content visible without JavaScript", _ratio_status(len(shells), n, 0.0, 0.2),
                         f"{len(shells)} pages show almost no text in the raw HTML.",
                         "Server-render or pre-render key content; most AI crawlers do not run JavaScript.", shells))

    has_schema = [p for p in pages if p.get("json_ld_count") or p.get("microdata_types")]
    checks.append(_check("schema_coverage", "Structured data coverage", _ratio_status(n - len(has_schema), n, 0.2, 0.6),
                         f"{len(has_schema)} of {n} pages carry structured data.",
                         "Add JSON-LD describing each page type (Article, Product, Service, FAQPage, BreadcrumbList)."))

    has_org = bool(types & {"organization", "corporation", "localbusiness"} | (types & LOCAL_TYPES))
    checks.append(_check("org_schema", "Organization schema", "pass" if has_org else "fail",
                         "Organization markup found." if has_org else "No Organization markup found.",
                         "Add Organization JSON-LD on the home page with name, logo and sameAs profiles.",
                         snippet=_snippet_org(ctx), snippet_lang="html"))

    has_site = "website" in types
    checks.append(_check("website_schema", "WebSite schema", "pass" if has_site else "warn",
                         "WebSite markup found." if has_site else "No WebSite markup found.",
                         "Add WebSite JSON-LD on the home page.", snippet=_snippet_website(ctx), snippet_lang="html"))

    bad = [p["url"] for p in pages if not p.get("html_lang")]
    checks.append(_check("lang", "Declared page language", _ratio_status(len(bad), n, 0.0),
                         f"{n - len(bad)} of {n} pages declare <html lang>.",
                         "Set <html lang=\"en\"> (or your language) on every page.", bad))

    bad = [p["url"] for p in pages if p.get("json_ld_invalid")]
    checks.append(_check("valid_jsonld", "Valid JSON-LD", _ratio_status(len(bad), n, 0.0, 0.1),
                         f"{len(bad)} pages contain JSON-LD that does not parse.",
                         "Fix the JSON syntax in the listed pages; invalid blocks are ignored by every engine.", bad))
    return checks


def _mod_llmo(ctx):
    pages, checks = ctx["indexable"], []
    paths = [urlparse(p["url"]).path.lower() for p in ctx["pages"]]

    checks.append(_check("llms_txt", "llms.txt brand summary", "pass" if ctx["llms_txt"] else "fail",
                         "Found /llms.txt." if ctx["llms_txt"] else "No /llms.txt: LLMs get no curated summary of your site.",
                         "Publish /llms.txt describing who you are, what you offer and your key pages.",
                         snippet=_snippet_llms(ctx), snippet_lang="markdown"))

    about = any("about" in x for x in paths)
    checks.append(_check("about", "About page", "pass" if about else "fail",
                         "About page found." if about else "No About page was crawled.",
                         "Create an About page with founding story, team, location and credentials; LLMs draw brand facts from it."))

    contact = any("contact" in x for x in paths)
    checks.append(_check("contact", "Contact page", "pass" if contact else "warn",
                         "Contact page found." if contact else "No Contact page was crawled.",
                         "Add a Contact page with email, phone and address."))

    hosts = list(dict.fromkeys((urlparse(s).hostname or "").removeprefix("www.") for s in ctx["social"]))
    n_social = len(hosts)
    checks.append(_check("profiles", "Linked brand profiles", "pass" if n_social >= 3 else ("warn" if n_social else "fail"),
                         f"{n_social} profile platforms linked." + (f" ({', '.join(hosts[:6])})" if n_social else ""),
                         "Link your official LinkedIn, YouTube, X, Instagram, Crunchbase or Wikipedia pages from the footer and in sameAs."))

    name = ctx["site_name"].lower()
    with_brand = [p for p in pages if name and name in (p.get("title") or "").lower()]
    checks.append(_check("brand_titles", "Consistent brand name in titles",
                         _ratio_status(len(pages) - len(with_brand), len(pages), 0.3, 0.7),
                         f"{len(with_brand)} of {len(pages)} titles include \"{ctx['site_name']}\".",
                         f"End titles with \" | {ctx['site_name']}\" so models connect pages to your brand."))

    has_desc = bool(ctx["description"])
    checks.append(_check("home_desc", "Clear home page summary", "pass" if has_desc and len(ctx["description"]) >= 70 else "warn",
                         ctx["description"][:160] or "Home page has no meta description.",
                         "Write a home page description that says plainly what you do, for whom and where."))
    return checks


def _mod_sxo(ctx):
    pages, checks = ctx["indexable"], []
    n = len(pages)

    bad = [p["url"] for p in pages if "width=device-width" not in (p.get("viewport") or "").replace(" ", "")]
    checks.append(_check("viewport", "Mobile viewport", _ratio_status(len(bad), n, 0.0),
                         f"{n - len(bad)} of {n} pages set a responsive viewport.",
                         "Add the responsive viewport meta tag to every page.", bad,
                         snippet='<meta name="viewport" content="width=device-width, initial-scale=1">', snippet_lang="html"))

    ttfbs = [float(p["ttfb_ms"]) for p in pages if p.get("ttfb_ms") is not None]
    med = round(statistics.median(ttfbs)) if ttfbs else None
    checks.append(_check("ttfb", "Server response time (TTFB)",
                         "info" if med is None else ("pass" if med <= 600 else ("warn" if med <= 1500 else "fail")),
                         f"Median TTFB {med} ms." if med is not None else "No timing data.",
                         "Use page caching, a CDN and faster hosting to bring TTFB under 600 ms."))

    heavy = [p["url"] for p in pages if int(p.get("html_size_bytes") or 0) > 250_000]
    checks.append(_check("weight", "HTML page weight under 250 KB", _ratio_status(len(heavy), n, 0.05),
                         f"{len(heavy)} pages exceed 250 KB of HTML.",
                         "Remove inline bloat (base64 images, large inline scripts/styles) and paginate long lists.", heavy))

    blocking = [p["url"] for p in pages if len(p.get("render_blocking_scripts") or []) > 2]
    checks.append(_check("render_blocking", "Few render-blocking scripts", _ratio_status(len(blocking), n, 0.1),
                         f"{len(blocking)} pages load 3+ blocking scripts in <head>.",
                         "Add defer or async to scripts that are not needed for first paint.", blocking))

    tiny = [p["url"] for p in pages if int(p.get("tiny_font_elements") or 0) > 0]
    checks.append(_check("fonts", "Readable font sizes", _ratio_status(len(tiny), n, 0.05),
                         f"{len(tiny)} pages use font sizes of 10px or smaller.",
                         "Use at least 16px body text on mobile.", tiny))

    cta = [p for p in pages if re.search(r"<(form|button)[\s>]|href=[\"'](tel:|mailto:|https?://wa\.me)", _html(p), re.I)]
    checks.append(_check("cta", "Clear calls to action", _ratio_status(n - len(cta), n, 0.3, 0.7),
                         f"{len(cta)} of {n} pages have a form, button, call or WhatsApp link.",
                         "Give each page one obvious next step (enquiry form, call, book, buy)."))

    broken = [p["url"] for p in ctx["all_pages"] if int(p.get("status_code") or 0) >= 400]
    checks.append(_check("dead_ends", "No broken pages", "pass" if not broken else ("warn" if len(broken) <= 2 else "fail"),
                         f"{len(broken)} crawled URLs return an error.",
                         "Fix or 301-redirect broken URLs and update links pointing to them.", broken))
    return checks


def _mod_local(ctx):
    pages, checks = ctx["pages"], []
    types = ctx["types"]
    html_all = "\n".join(_html(p) for p in pages[:60])

    local = bool(types & LOCAL_TYPES)
    checks.append(_check("localbusiness", "LocalBusiness schema", "pass" if local else "fail",
                         "LocalBusiness markup found." if local else "No LocalBusiness (or sub-type) markup found.",
                         "Add LocalBusiness JSON-LD with name, address, phone, hours and geo coordinates.",
                         snippet=_snippet_org(ctx, "LocalBusiness"), snippet_lang="html"))

    phone = bool(re.search(r'href=["\']tel:', html_all, re.I) or re.search(r'"telephone"\s*:', html_all))
    checks.append(_check("phone", "Click-to-call phone number", "pass" if phone else "fail",
                         "Phone link found." if phone else "No tel: link or telephone in schema.",
                         "Show your phone number as a tap-to-call link: <a href=\"tel:+91XXXXXXXXXX\">.",
                         snippet='<a href="tel:+910000000000">+91 00000 00000</a>', snippet_lang="html"))

    address = bool(re.search(r'"PostalAddress"|<address[\s>]|itemprop=["\']address', html_all, re.I))
    checks.append(_check("address", "Business address (NAP)", "pass" if address else "fail",
                         "Address markup found." if address else "No structured or <address> business address found.",
                         "Publish the same Name, Address and Phone on the site, Google Business Profile and directories."))

    maps = bool(re.search(r"google\.[a-z.]+/maps|maps\.google\.|goo\.gl/maps|maps\.app\.goo\.gl", html_all, re.I))
    checks.append(_check("maps", "Map embed or directions link", "pass" if maps else "warn",
                         "Google Maps link/embed found." if maps else "No Google Maps embed or link.",
                         "Embed your Google Maps location on the contact page and link to directions."))

    hours = bool(re.search(r"openingHours", html_all))
    checks.append(_check("hours", "Opening hours", "pass" if hours else "warn",
                         "Opening hours markup found." if hours else "No openingHours in structured data.",
                         "Add openingHoursSpecification to your LocalBusiness schema and show hours on the page."))

    geo = bool(re.search(r'"geo"\s*:|"latitude"', html_all))
    checks.append(_check("geo", "Geo coordinates", "pass" if geo else "info",
                         "Geo coordinates found." if geo else "No latitude/longitude in schema."))

    city_pages = [p for p in pages if re.search(r"/(locations?|branches?|areas?|city|service-area)", urlparse(p["url"]).path, re.I)]
    checks.append(_check("location_pages", "Location / service-area pages", "pass" if city_pages else "info",
                         f"{len(city_pages)} location pages found.",
                         "Create a page per city or branch you serve with unique local content."))
    return checks


def _mod_technical(ctx):
    pages, checks, meta = ctx["all_pages"], [], ctx["meta"]

    checks.append(_check("https", "HTTPS", "pass" if ctx["is_https"] else "fail",
                         "Site is served over HTTPS." if ctx["is_https"] else "Site is not on HTTPS.",
                         "Install an SSL certificate and 301-redirect all http:// URLs to https://."))

    robots_ok = bool(meta.get("robots_txt_found")) and not meta.get("robots_txt_invalid")
    checks.append(_check("robots", "Valid robots.txt", "pass" if robots_ok else "fail",
                         "robots.txt found and valid." if robots_ok else (meta.get("robots_txt_error") or "robots.txt missing."),
                         "Publish /robots.txt with your rules and a Sitemap: line.",
                         snippet=f"User-agent: *\nAllow: /\n\nSitemap: {ctx['origin']}/sitemap.xml\n", snippet_lang="text"))

    sm_ok = bool(meta.get("sitemap_found")) and not meta.get("sitemap_invalid")
    checks.append(_check("sitemap", "XML sitemap", "pass" if sm_ok else "fail",
                         f"Sitemap with {len(meta.get('sitemap_urls') or [])} URLs." if sm_ok else (meta.get("sitemap_error") or "No sitemap.xml found."),
                         "Generate /sitemap.xml listing all indexable pages and submit it in Google Search Console."))

    errors = [p["url"] for p in pages if int(p.get("status_code") or 0) >= 400]
    checks.append(_check("status", "No 4xx/5xx pages", "pass" if not errors else ("warn" if len(errors) <= 2 else "fail"),
                         f"{len(errors)} crawled URLs return an error status.",
                         "Fix broken URLs or 301-redirect them to the closest live page.", errors))

    chains = [p["url"] for p in pages if len(p.get("redirect_chain") or []) > 1 or p.get("redirect_loop")]
    checks.append(_check("redirects", "No redirect chains or loops", "pass" if not chains else "warn",
                         f"{len(chains)} URLs pass through 2+ redirects.",
                         "Point links and redirects straight at the final URL.", chains))

    ok = ctx["pages"]
    noindex = [p["url"] for p in ok if p.get("is_noindex")]
    checks.append(_check("noindex", "Indexable pages", _ratio_status(len(noindex), len(ok), 0.1, 0.4),
                         f"{len(noindex)} of {len(ok)} pages are set to noindex.",
                         "Make sure only pages you really want hidden carry noindex.", noindex))

    conflicts = [p["url"] for p in ok if int(p.get("canonical_count") or 0) > 1]
    checks.append(_check("canonical_conflicts", "Single canonical per page", "pass" if not conflicts else "fail",
                         f"{len(conflicts)} pages declare more than one canonical.",
                         "Keep exactly one rel=canonical per page (themes and SEO plugins often both add one).", conflicts))

    mixed = [p["url"] for p in ok if p.get("mixed_content_urls")]
    checks.append(_check("mixed", "No mixed content", "pass" if not mixed else "fail",
                         f"{len(mixed)} HTTPS pages load http:// resources.",
                         "Change every http:// asset URL to https://.", mixed))

    uncompressed = [p["url"] for p in ok if not (p.get("content_encoding") or "").strip()]
    checks.append(_check("compression", "Gzip / Brotli compression", _ratio_status(len(uncompressed), len(ok), 0.1),
                         f"{len(ok) - len(uncompressed)} of {len(ok)} pages are served compressed.",
                         "Enable gzip or Brotli on your server or CDN.", uncompressed))
    return checks


def _mod_entity(ctx):
    checks, types, nodes = [], ctx["types"], ctx["nodes"]

    orgs = _nodes_of_type(nodes, "Organization", "Corporation", "LocalBusiness", "Person", *LOCAL_TYPES)
    checks.append(_check("entity_schema", "Organization or Person entity", "pass" if orgs else "fail",
                         f"{len(orgs)} entity definitions found." if orgs else "No Organization/Person entity is defined.",
                         "Define your main entity once with Organization (or Person) JSON-LD on the home page.",
                         snippet=_snippet_org(ctx), snippet_lang="html"))

    same_as = set()
    for _, n in orgs:
        v = n.get("sameAs")
        same_as |= set(v if isinstance(v, list) else [v] if v else [])
    strong = [s for s in same_as if re.search(r"wikipedia\.org|wikidata\.org|crunchbase\.com|linkedin\.com", str(s))]
    checks.append(_check("same_as", "sameAs links to authority profiles",
                         "pass" if len(same_as) >= 3 and strong else ("warn" if same_as else "fail"),
                         f"{len(same_as)} sameAs links ({len(strong)} to Wikipedia/Wikidata/LinkedIn/Crunchbase).",
                         "List your official profiles in sameAs, including Wikidata/Wikipedia or LinkedIn where they exist."))

    ids = [n for _, n in nodes if isinstance(n.get("@id"), str)]
    checks.append(_check("ids", "Stable @id identifiers", "pass" if ids else "warn",
                         f"{len(ids)} schema nodes use @id." if ids else "No @id used to link schema nodes.",
                         "Give your Organization and WebSite nodes an @id (e.g. https://site.com/#organization) and reference it from other pages."))

    logo = any(n.get("logo") for _, n in orgs)
    checks.append(_check("logo", "Logo in entity markup", "pass" if logo else "warn",
                         "Logo declared." if logo else "No logo in Organization markup.",
                         "Add a square logo URL (at least 112x112 px) to your Organization schema."))

    crumbs = "breadcrumblist" in types
    checks.append(_check("breadcrumbs", "BreadcrumbList markup", "pass" if crumbs else "warn",
                         "Breadcrumbs found." if crumbs else "No BreadcrumbList markup.",
                         "Add BreadcrumbList JSON-LD so engines understand how your topics relate."))

    about = any(n.get("about") or n.get("mentions") for _, n in nodes)
    checks.append(_check("about_mentions", "about / mentions properties", "pass" if about else "info",
                         "Topic entities linked via about/mentions." if about else "No about/mentions properties (advanced)."))
    return checks


def _mod_aso(ctx):
    checks, pages = [], ctx["pages"]
    html_all = "\n".join(_html(p) for p in pages[:80])
    ios = sorted(set(re.findall(r"https?://(?:apps|itunes)\.apple\.com/[^\s\"'<>]+", html_all)))
    android = sorted(set(re.findall(r"https?://play\.google\.com/store/apps/details\?id=[\w.]+", html_all)))
    has_app_links = bool(ios or android)

    if not has_app_links and not ctx["aasa"] and not ctx["assetlinks"]:
        checks.append(_check("no_app", "Mobile app detected", "info",
                             "No App Store or Google Play links were found, so ASO checks are skipped. "
                             "If you have an app, link to it from your site and re-run the audit."))
        return checks

    checks.append(_check("store_links", "App store links on the site", "pass" if ios and android else "warn",
                         f"App Store: {len(ios)} link(s), Google Play: {len(android)} link(s).",
                         "Link both store listings (with official badges) from the home page and footer.", ios + android))

    banner = bool(re.search(r'name=["\']apple-itunes-app["\']', html_all, re.I))
    checks.append(_check("smart_banner", "iOS Smart App Banner", "pass" if banner or not ios else "warn",
                         "Smart App Banner found." if banner else "No apple-itunes-app meta tag.",
                         "Add the Smart App Banner meta tag so Safari users can open or install the app.",
                         snippet='<meta name="apple-itunes-app" content="app-id=YOUR_APP_ID">', snippet_lang="html"))

    checks.append(_check("universal_links", "iOS Universal Links file", "pass" if ctx["aasa"] else "warn",
                         "apple-app-site-association found." if ctx["aasa"] else "No /.well-known/apple-app-site-association.",
                         "Publish apple-app-site-association so links open inside your iOS app."))

    checks.append(_check("app_links", "Android App Links file", "pass" if ctx["assetlinks"] else "warn",
                         "assetlinks.json found." if ctx["assetlinks"] else "No /.well-known/assetlinks.json.",
                         "Publish assetlinks.json so links open inside your Android app."))

    app_schema = bool(ctx["types"] & {"softwareapplication", "mobileapplication"})
    checks.append(_check("app_schema", "MobileApplication schema", "pass" if app_schema else "warn",
                         "App schema found." if app_schema else "No SoftwareApplication/MobileApplication markup.",
                         "Describe your app with MobileApplication JSON-LD (name, operatingSystem, rating, offers).",
                         snippet='<script type="application/ld+json">\n' + json.dumps({
                             "@context": "https://schema.org", "@type": "MobileApplication",
                             "name": ctx["site_name"], "operatingSystem": "ANDROID, IOS",
                             "applicationCategory": "BusinessApplication",
                             "offers": {"@type": "Offer", "price": "0", "priceCurrency": "INR"},
                         }, indent=2) + "\n</script>", snippet_lang="html"))
    return checks


def _paragraph_text(html):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html))).strip()


def _site_has_path(ctx, pattern):
    """True when a crawled page or an internal link has a matching path (the crawl may stop before reaching it)."""
    urls = [p["url"] for p in ctx["pages"]] + [u for p in ctx["pages"] for u in (p.get("internal_links") or [])]
    return any(re.search(pattern, urlparse(u).path, re.I) for u in urls)


def _mod_vso(ctx):
    pages, checks, types = ctx["indexable"], [], ctx["types"]
    n = len(pages)

    questions, q_pages = _question_headings(pages)
    checks.append(_check("voice_questions", "Spoken-style question headings",
                         "pass" if len(q_pages) >= max(1, n * 0.2) else ("warn" if q_pages else "fail"),
                         f"{len(questions)} question headings across {len(q_pages)} pages.",
                         "Use the full questions people say out loud (Who installs..., How much does... cost, Where can I...) as H2/H3 headings."))

    answered, long_answers = 0, []
    for p in pages:
        for heading, para in re.findall(r"<h[23][^>]*>(.*?)</h[23]>\s*(?:<div[^>]*>\s*)*<p[^>]*>(.*?)</p>", _html(p), re.I | re.S):
            if not _is_question(_paragraph_text(heading)):
                continue
            words = len(_paragraph_text(para).split())
            if 5 <= words <= 60:
                answered += 1
            else:
                long_answers.append(p["url"])
    total = answered + len(long_answers)
    checks.append(_check("voice_answers", "Short spoken answers (up to 60 words)",
                         "pass" if answered and not long_answers else ("warn" if answered else "fail"),
                         f"{answered} of {total} question headings with a paragraph below them are answered in 5-60 words."
                         if total else "No question heading is directly followed by an answer paragraph.",
                         "Put a direct answer of about 30 words straight after each question; assistants read out one short passage.",
                         long_answers))

    has_faq = bool(types & {"faqpage", "qapage"})
    checks.append(_check("voice_faq", "FAQ markup for assistants", "pass" if has_faq else "warn",
                         "FAQ schema found." if has_faq else "No FAQPage or QAPage markup found.",
                         "Add FAQPage JSON-LD so assistants can match a spoken question to your answer.",
                         snippet=_snippet_faq(list(dict.fromkeys(questions))), snippet_lang="html"))

    hard, measured = [], 0
    for p in pages:
        paragraphs = [_paragraph_text(x) for x in re.findall(r"<p(?:\s[^>]*)?>(.*?)</p>", _html(p), re.I | re.S)]
        sentences = [s for para in paragraphs for s in re.split(r"[.!?\u0964]+(?:\s|$)", para) if len(s.split()) >= 3]
        if len(sentences) >= 3:
            measured += 1
            if sum(len(s.split()) for s in sentences) / len(sentences) > 22:
                hard.append(p["url"])
    checks.append(_check("voice_sentences", "Easy-to-speak sentences", _ratio_status(len(hard), measured, 0.1, 0.5),
                         f"{measured - len(hard)} of {measured} pages with enough text average 22 words or fewer per sentence."
                         if measured else "Not enough paragraph text to measure.",
                         "Shorten sentences to under about 20 words and use everyday words.", hard))

    html_all = "\n".join(_html(p) for p in ctx["pages"][:60])
    has_local = bool(types & LOCAL_TYPES)
    has_phone = bool(re.search(r'href=["\']tel:|"telephone"\s*:', html_all, re.I))
    checks.append(_check("voice_local", "Ready for \"near me\" voice searches",
                         "pass" if has_local and has_phone else ("warn" if has_local or has_phone else "fail"),
                         f"LocalBusiness markup: {'found' if has_local else 'missing'}. Callable phone number: {'found' if has_phone else 'missing'}.",
                         "Add LocalBusiness JSON-LD and a tap-to-call number so assistants can name, call and direct people to you.",
                         snippet=_snippet_org(ctx, "LocalBusiness"), snippet_lang="html"))

    ttfbs = [float(p["ttfb_ms"]) for p in pages if p.get("ttfb_ms") is not None]
    med = round(statistics.median(ttfbs)) if ttfbs else None
    checks.append(_check("voice_speed", "Fast response for voice results",
                         "info" if med is None else ("pass" if med <= 600 else ("warn" if med <= 1500 else "fail")),
                         f"Median server response {med} ms." if med is not None else "No timing data.",
                         "Use page caching, a CDN and faster hosting to respond in under 600 ms."))

    speak = "speakablespecification" in types or any('"speakable"' in _html(p) for p in pages)
    checks.append(_check("voice_speakable", "Speakable markup", "pass" if speak else "info",
                         "Speakable markup found." if speak else "No speakable markup (optional; Google supports it mainly for news content)."))
    return checks


_VIDEO_EMBED = re.compile(
    r"<iframe\b[^>]*(?:youtube(?:-nocookie)?\.com/embed|player\.vimeo\.com|dailymotion\.com/embed|wistia\.)[^>]*>", re.I)
_VIDEO_TAG = re.compile(r"<video\b.*?(?:</video>|/>)", re.I | re.S)


def _snippet_video(ctx):
    data = {
        "@context": "https://schema.org", "@type": "VideoObject",
        "name": "Video title", "description": "What the video shows.",
        "thumbnailUrl": [f"{ctx['origin']}/video-thumbnail.jpg"],
        "uploadDate": "YYYY-MM-DDT00:00:00+05:30", "duration": "PT1M30S",
        "contentUrl": f"{ctx['origin']}/video.mp4", "embedUrl": "https://www.youtube.com/embed/VIDEO_ID",
    }
    return '<script type="application/ld+json">\n' + json.dumps(data, indent=2) + "\n</script>"


def _mod_veo(ctx):
    pages, checks = ctx["indexable"], []
    embeds = [(p["url"], m) for p in pages for m in _VIDEO_EMBED.findall(_html(p))]
    files = [(p["url"], m) for p in pages for m in _VIDEO_TAG.findall(_html(p))]
    video_pages = list(dict.fromkeys(u for u, _ in embeds + files))
    nodes = _nodes_of_type(ctx["nodes"], "VideoObject")

    if not video_pages and not nodes:
        checks.append(_check("no_video", "Videos on the site", "info",
                             "No videos were found on the crawled pages, so video checks are skipped. Add a product demo, "
                             "how-to or customer video to a key page and re-run the audit."))
        return checks

    checks.append(_check("video_found", "Videos on the site", "pass",
                         f"{len(embeds)} embedded and {len(files)} self-hosted video(s) on {len(video_pages)} page(s)."))

    marked = {u for u, _ in nodes}
    missing = [u for u in video_pages if u not in marked]
    checks.append(_check("video_schema", "VideoObject schema", "pass" if not missing else ("warn" if nodes else "fail"),
                         f"{len(video_pages) - len(missing)} of {len(video_pages)} video pages have VideoObject markup.",
                         "Add VideoObject JSON-LD to each page with a video so it can appear in video results.", missing,
                         snippet=_snippet_video(ctx), snippet_lang="html"))

    incomplete = [u for u, node in nodes if any(not node.get(k) for k in ("name", "thumbnailUrl", "uploadDate"))]
    checks.append(_check("video_fields", "Complete video details",
                         "info" if not nodes else ("pass" if not incomplete else "fail"),
                         f"{len(nodes) - len(incomplete)} of {len(nodes)} VideoObject items have a name, thumbnail and upload date."
                         if nodes else "Checked once VideoObject markup is added.",
                         "Google requires name, thumbnailUrl and uploadDate; also add description and duration.", incomplete))

    untitled = [u for u, tag in embeds if not re.search(r"\btitle=[\"'][^\"']+", tag, re.I)]
    checks.append(_check("video_titles", "Titles on embedded videos", _ratio_status(len(untitled), len(embeds), 0.0),
                         f"{len(embeds) - len(untitled)} of {len(embeds)} embeds have a title." if embeds else "No embedded videos.",
                         "Add a descriptive title attribute to every video iframe.", untitled, affected=len(untitled)))

    no_poster = [u for u, tag in files if not re.search(r"\bposter=", tag, re.I)]
    checks.append(_check("video_poster", "Preview image on self-hosted videos", _ratio_status(len(no_poster), len(files), 0.0),
                         f"{len(files) - len(no_poster)} of {len(files)} self-hosted videos have a poster image." if files else "No self-hosted videos.",
                         "Add poster=\"thumbnail.jpg\" to each <video> tag.", no_poster, affected=len(no_poster)))

    no_captions = [u for u, tag in files if not re.search(r"<track\b", tag, re.I)]
    checks.append(_check("video_captions", "Captions on self-hosted videos",
                         "info" if not files else ("warn" if no_captions else "pass"),
                         f"{len(files) - len(no_captions)} of {len(files)} self-hosted videos have a caption track."
                         if files else "No self-hosted videos. Check captions for embeds on YouTube or Vimeo.",
                         "Add a <track kind=\"captions\"> file. Silent background videos can be ignored.", no_captions, affected=len(no_captions)))

    eager = [u for u, tag in embeds if not re.search(r"loading=[\"']lazy|data-(?:lazy-)?src=", tag, re.I)]
    checks.append(_check("video_lazy", "Lazy-loaded embeds", "info" if not embeds else ("warn" if eager else "pass"),
                         f"{len(embeds) - len(eager)} of {len(embeds)} embeds load only when needed." if embeds else "No embedded videos.",
                         "Add loading=\"lazy\" to video iframes that are below the first screen.", eager, affected=len(eager)))

    channel = any(re.search(r"youtube\.com/(?:@|c/|channel/|user/)|//(?:www\.)?vimeo\.com/[a-z]", u, re.I)
                  for p in ctx["pages"] for u in (p.get("external_links") or []))
    checks.append(_check("video_channel", "Link to your video channel", "pass" if channel else "warn",
                         "YouTube or Vimeo channel linked." if channel else "No YouTube or Vimeo channel link found.",
                         "Link your channel from the footer and from pages with videos."))
    return checks


_SOCIAL_NETWORKS = ("facebook.com", "instagram.com", "linkedin.com", "x.com", "twitter.com", "youtube.com",
                    "tiktok.com", "pinterest.com", "threads.net", "threads.com")
_SHARE_LINK = re.compile(r"facebook\.com/(?:sharer|share\.php|dialog/share)|(?:twitter|x)\.com/(?:intent|share)|"
                         r"linkedin\.com/(?:shareArticle|sharing|cws)|pinterest\.[a-z.]+/pin/create|"
                         r"(?:wa\.me/?|(?:api|web)\.whatsapp\.com/send/?)\?text=", re.I)


def _social_network(url):
    host = (urlparse(url).hostname or "").lower()
    found = next((d for d in _SOCIAL_NETWORKS if host == d or host.endswith("." + d)), None)
    return "x.com" if found == "twitter.com" else found


def _mod_smo(ctx):
    pages, checks = ctx["indexable"], []
    n = len(pages)
    og = [(p["url"], p.get("open_graph") or {}) for p in pages]
    first = pages[0] if pages else {}

    bad = [u for u, o in og if not (o.get("title") and o.get("description"))]
    checks.append(_check("og_text", "Open Graph title and description", _ratio_status(len(bad), n, 0.05),
                         f"{n - len(bad)} of {n} pages set og:title and og:description.",
                         "Add Open Graph tags so shared links show the right headline and text.", bad,
                         snippet="\n".join([
                             f'<meta property="og:title" content="{escape(first.get("title") or ctx["site_name"])}">',
                             f'<meta property="og:description" content="{escape(first.get("meta_description") or "One-sentence summary of this page.")}">',
                             f'<meta property="og:url" content="{escape(first.get("url") or ctx["origin"])}">',
                             '<meta property="og:type" content="website">']), snippet_lang="html"))

    bad = [u for u, o in og if not str(o.get("image") or "").lower().startswith(("http://", "https://"))]
    checks.append(_check("og_image", "Share image on every page", _ratio_status(len(bad), n, 0.05),
                         f"{n - len(bad)} of {n} pages set og:image with a full URL.",
                         "Add a 1200 x 630 px share image, using its full https:// address.", bad,
                         snippet='<meta property="og:image" content="[Full https:// address of a 1200 x 630 image]">', snippet_lang="html"))

    bad = [p["url"] for p in pages if not (p.get("twitter_card") or {}).get("card")]
    checks.append(_check("twitter_card", "X (Twitter) card", "pass" if len(bad) <= n * 0.1 else "warn",
                         f"{n - len(bad)} of {n} pages set twitter:card.",
                         "Add the twitter:card tag to show a large image when links are posted on X.", bad,
                         snippet='<meta name="twitter:card" content="summary_large_image">', snippet_lang="html"))

    links = {u for p in ctx["pages"] for u in (p.get("external_links") or [])}
    profiles = {_social_network(u) for u in links
                if _social_network(u) and not _SHARE_LINK.search(u) and urlparse(u).path.strip("/")}
    checks.append(_check("social_profiles", "Social profiles linked",
                         "pass" if len(profiles) >= 3 else ("warn" if profiles else "fail"),
                         f"{len(profiles)} social networks linked" + (f": {', '.join(sorted(profiles))}." if profiles else "."),
                         "Link your active Facebook, Instagram, LinkedIn, YouTube or X pages from the header or footer."))

    same_as = set()
    for _, node in _nodes_of_type(ctx["nodes"], "Organization", "Corporation", "Person", *LOCAL_TYPES):
        v = node.get("sameAs")
        same_as |= {str(s) for s in (v if isinstance(v, list) else [v] if v else []) if _social_network(str(s))}
    checks.append(_check("social_same_as", "Social profiles in structured data", "pass" if same_as else "warn",
                         f"{len(same_as)} social profiles listed in sameAs.",
                         "List your official social pages in the sameAs field of your Organization schema.",
                         snippet=_snippet_org(ctx), snippet_lang="html"))

    sharing = [p for p in pages if _SHARE_LINK.search(_html(p)) or re.search(r"addtoany|addthis|sharethis|navigator\.share", _html(p), re.I)]
    checks.append(_check("share_buttons", "Share buttons", "pass" if sharing else "warn",
                         f"{len(sharing)} of {n} pages have share buttons.",
                         "Add WhatsApp, Facebook and LinkedIn share buttons to articles, products and projects."))
    return checks


def _mod_eeat(ctx):
    pages, checks, types = ctx["indexable"], [], ctx["types"]
    html_all = "\n".join(_html(p) for p in ctx["pages"][:60])
    text_all = "\n".join(p.get("content") or p.get("main_content") or "" for p in ctx["pages"][:60])

    proof = re.search(r"\b\d+\s*\+?\s*years?\b.{0,30}\b(?:experience|expertise|business|industry|excellence)|"
                      r"\bcase stud(?:y|ies)\b|\bour (?:projects|portfolio|clients)\b|\b(?:since|established in|founded in) (?:19|20)\d\d\b",
                      text_all, re.I)
    checks.append(_check("experience", "Experience: proof of real work", "pass" if proof else "warn",
                         f"Found: \"{proof.group(0).strip()[:80]}\"." if proof else "No years of experience, case studies, projects or client work were found.",
                         "Show first-hand experience: completed projects with photos, case studies, years in business and client names."))

    people = _nodes_of_type(ctx["nodes"], "Person")
    named = [p for p in pages if re.search(r'"author"\s*:|rel=["\']author|name=["\']author|class=["\'][^"\']*\b(?:author|byline)\b', _html(p), re.I)]
    checks.append(_check("expertise", "Expertise: named authors or experts",
                         "pass" if people and named else ("warn" if people or named else "fail"),
                         f"{len(named)} pages name an author; {len(people)} Person entries in structured data.",
                         "Name the author or expert behind your content, with a short bio, job title and Person schema.",
                         snippet='<script type="application/ld+json">\n' + json.dumps({
                             "@context": "https://schema.org", "@type": "Person", "name": "Full name", "jobTitle": "Job title",
                             "worksFor": {"@type": "Organization", "name": ctx["site_name"]},
                             "sameAs": ["https://www.linkedin.com/in/profile"],
                         }, indent=2) + "\n</script>", snippet_lang="html"))

    cred = re.search(r"\bISO[\s-]?\d{4,5}\b|\b(?:certified|accredited|licensed|award[- ]winning|certifications?|accreditations?)\b", text_all, re.I)
    checks.append(_check("credentials", "Authority: certifications or awards", "pass" if cred else "warn",
                         f"Found: \"{cred.group(0)}\"." if cred else "No certifications, licences or awards are mentioned.",
                         "List genuine certifications, memberships, licences and awards, and link to the issuer."))

    about = _site_has_path(ctx, r"about|our-story|who-we-are|company-profile|our-team")
    checks.append(_check("about", "Authority: About page", "pass" if about else "fail",
                         "About page found." if about else "No About page was found.",
                         "Add an About page with your story, team, location and qualifications."))

    has_contact = _site_has_path(ctx, r"contact|reach-us|get-in-touch")
    has_details = bool(re.search(r'href=["\'](?:tel:|mailto:)|"telephone"\s*:', html_all, re.I))
    checks.append(_check("contact", "Trust: contact details",
                         "pass" if has_contact and has_details else ("warn" if has_contact or has_details else "fail"),
                         f"Contact page: {'found' if has_contact else 'missing'}. Phone or email link: {'found' if has_details else 'missing'}.",
                         "Show a phone number, email and address on a Contact page linked from every page."))

    privacy = _site_has_path(ctx, r"privacy")
    terms = _site_has_path(ctx, r"terms|refund|return-policy|shipping-policy|disclaimer")
    checks.append(_check("policies", "Trust: privacy policy and terms",
                         "pass" if privacy and terms else ("warn" if privacy or terms else "fail"),
                         f"Privacy policy: {'found' if privacy else 'missing'}. Terms or refund policy: {'found' if terms else 'missing'}.",
                         "Publish a privacy policy and terms, and link both from the footer."))

    review_schema = bool(types & {"review", "aggregaterating"})
    review_text = bool(re.search(r"\b(?:testimonials?|customer reviews?|client reviews?|what our (?:customers|clients) say)\b", text_all, re.I))
    checks.append(_check("reviews", "Trust: reviews or testimonials", "pass" if review_schema or review_text else "warn",
                         "Review markup found." if review_schema else ("Testimonials found on the site." if review_text else "No reviews or testimonials were found."),
                         "Show genuine customer reviews with names, and link to your Google or other review profile."))

    checks.append(_check("secure", "Trust: secure site (HTTPS)", "pass" if ctx["is_https"] else "fail",
                         "Site is served over HTTPS." if ctx["is_https"] else "Site is not on HTTPS.",
                         "Install an SSL certificate and redirect all http:// URLs to https://."))
    return checks


RUNNERS = {
    "seo": _mod_seo, "geo": _mod_geo, "aeo": _mod_aeo, "aio": _mod_aio, "llmo": _mod_llmo,
    "sxo": _mod_sxo, "local": _mod_local, "technical": _mod_technical, "entity": _mod_entity, "aso": _mod_aso,
    "vso": _mod_vso, "veo": _mod_veo, "smo": _mod_smo, "eeat": _mod_eeat,
}


def normalize_module_selection(selected) -> list[str]:
    if not selected:
        return list(MODULE_IDS)
    chosen = [m for m in MODULE_IDS if m in {str(s).lower() for s in selected}]
    return chosen or list(MODULE_IDS)


_STATUS_SEVERITY = {"fail": "High", "warn": "Medium", "info": "Low"}


def build_module_fix_request(module: dict, check_id: str | None = None) -> tuple[list[dict], str]:
    """Issues + question for the AI fix plan of one module (or one check). Raises ValueError if nothing to fix."""
    checks = [c for c in module.get("checks", []) if c.get("status") in ("fail", "warn")]
    if check_id:
        checks = [c for c in checks if c.get("id") == check_id]
    if not checks:
        raise ValueError("Nothing to fix: every check in this selection passed.")
    issues = [
        {
            "title": c["title"],
            "severity": _STATUS_SEVERITY.get(c["status"], "Medium"),
            "category": module["name"],
            "detail": c.get("detail", ""),
            "suggested_fix": c.get("fix", ""),
            "affected_count": c.get("affected", 0),
            "sample_urls": c.get("sample_urls", [])[:5],
        }
        for c in checks
    ]
    focus = f'the check "{checks[0]["title"]}"' if check_id else f"all failing {module['short']} checks"
    question = (
        f"Act as a {module['name']} ({module['short']}) specialist. For {focus} on this website, give a "
        "prioritised, step-by-step fix plan. For each item: what to change, exactly where, and the ready-to-paste "
        "code or text (HTML, JSON-LD, robots.txt, llms.txt or copy) tailored to this site. Finish with how to verify the fix."
    )
    return issues, question


def run_optimization_modules(pages: list[dict], meta: dict, start_url: str, selected=None) -> dict:
    """Run the selected modules and return {selected, results: {id: result}, overall_score}."""
    chosen = normalize_module_selection(selected)
    ctx = _build_context(pages, meta, start_url)
    results = {}
    for mod in MODULES:
        if mod["id"] not in chosen:
            continue
        try:
            checks = RUNNERS[mod["id"]](ctx) if ctx["pages"] else [
                _check("no_pages", "Pages available", "fail", "No pages could be fetched, so this module could not run.",
                       "Make sure the site is online and not blocking our crawler, then re-run the audit.")]
        except Exception as err:  # one broken module must not sink the audit
            checks = [_check("error", "Module error", "info", f"This module could not finish: {err}")]
        score = _score(checks)
        results[mod["id"]] = {
            **mod,
            "score": score,
            "grade": _grade(score),
            "applicable": score is not None,
            "passed": sum(1 for c in checks if c["status"] == "pass"),
            "warnings": sum(1 for c in checks if c["status"] == "warn"),
            "failed": sum(1 for c in checks if c["status"] == "fail"),
            "checks": checks,
        }
    scores = [r["score"] for r in results.values() if r["score"] is not None]
    return {
        "selected": chosen,
        "overall_score": round(sum(scores) / len(scores)) if scores else None,
        "results": results,
    }
