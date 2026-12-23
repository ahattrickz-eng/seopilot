"""Module: offpage_analyzer.
Dedicated Off-Page SEO analysis module with 100% honest, non-fabricated reporting:
- Integrates external backlink & authority APIs ONLY when valid credentials exist
  (DataForSEO Backlinks API, Moz Links API, OpenPageRank API, Google Places API).
- Extracts & verifies real crawled Off-Page signals directly from the audited website
  (official social profiles & HTTP reachability, Schema.org Organization/LocalBusiness
  sameAs & NAP citations, aggregateRating/reviews markup, DNS hosting IPs).
- Queries free public mention indexes (Hacker News Algolia API & Wikipedia API) with
  transparent source attribution.
- Explicitly marks any unconfigured external metric as unavailable instead of inventing data.
"""

from datetime import datetime, timezone
import re
import socket
from urllib.parse import urlparse

import httpx

from app.config.settings import settings
from app.seo_analyzer.seo_scorer import get_seo_grade
from app.utils.logger import logger

SOCIAL_PLATFORM_DOMAINS = {
    "facebook.com": "Facebook",
    "fb.com": "Facebook",
    "instagram.com": "Instagram",
    "linkedin.com": "LinkedIn",
    "twitter.com": "X (Twitter)",
    "x.com": "X (Twitter)",
    "youtube.com": "YouTube",
    "youtu.be": "YouTube",
    "github.com": "GitHub",
    "pinterest.com": "Pinterest",
    "tiktok.com": "TikTok",
}

DIRECTORY_CITATION_DOMAINS = {
    "google.com/maps": "Google Business Profile",
    "g.page": "Google Business Profile",
    "yelp.com": "Yelp",
    "trustpilot.com": "Trustpilot",
    "glassdoor.com": "Glassdoor",
    "clutch.co": "Clutch",
    "crunchbase.com": "Crunchbase",
    "justdial.com": "Justdial",
    "sulekha.com": "Sulekha",
    "g2.com": "G2",
    "capterra.com": "Capterra",
    "bbb.org": "Better Business Bureau",
}

BOT_PROTECTED_STATUSES = {401, 403, 429, 999}


def _clean_domain(url_or_domain: str) -> str:
    raw = (url_or_domain or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = f"https://{raw}"
    host = (urlparse(raw).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _brand_name_from_domain(domain: str) -> str:
    root = (domain or "").split(".")[0]
    return re.sub(r"[-_]+", " ", root).strip().title() or domain


def _resolve_dns_ips(domain: str) -> list[str]:
    if not domain:
        return []
    try:
        infos = socket.getaddrinfo(domain, None)
        ips = list(dict.fromkeys(info[4][0] for info in infos if info and info[4]))
        return ips[:6]
    except Exception:
        return []


def _extract_on_site_offpage_signals(
    website_url: str,
    pages: list[dict],
    external_status_map: dict[str, int | None],
) -> dict:
    """Extract real social profiles, Organization/LocalBusiness NAP, sameAs citations, and Schema reviews."""
    social_profiles: dict[str, dict] = {}
    directory_citations: dict[str, dict] = {}
    org_schemas: list[dict] = []
    local_business_schemas: list[dict] = []
    same_as_links: list[str] = []
    schema_ratings: list[dict] = []

    def _walk_schema(node):
        if isinstance(node, list):
            for item in node:
                _walk_schema(item)
            return
        if not isinstance(node, dict):
            return
        if isinstance(node.get("@graph"), list):
            _walk_schema(node["@graph"])

        raw_type = node.get("@type")
        types = [str(t).lower() for t in (raw_type if isinstance(raw_type, list) else [raw_type]) if t]

        if any("organization" in t or "corporation" in t for t in types):
            org_schemas.append(node)
        if any("localbusiness" in t or "store" in t or "restaurant" in t or "professionalservice" in t for t in types):
            local_business_schemas.append(node)

        same_as = node.get("sameAs")
        if isinstance(same_as, str) and same_as.strip():
            same_as_links.append(same_as.strip())
        elif isinstance(same_as, list):
            for s in same_as:
                if isinstance(s, str) and s.strip():
                    same_as_links.append(s.strip())

        agg = node.get("aggregateRating")
        if isinstance(agg, dict) and agg.get("ratingValue") is not None:
            schema_ratings.append({
                "rating_value": agg.get("ratingValue"),
                "review_count": agg.get("reviewCount") or agg.get("ratingCount"),
                "best_rating": agg.get("bestRating", 5),
                "source": "On-site Schema.org aggregateRating",
            })

    for page in pages or []:
        if (page.get("status_code") or 500) >= 400:
            continue
        p_url = page.get("url", website_url)

        for ld in page.get("json_ld_items") or []:
            _walk_schema(ld)

        for ext_url in page.get("external_links") or []:
            lower = ext_url.lower()
            parsed = urlparse(ext_url)
            host = (parsed.hostname or "").lower().removeprefix("www.")

            # Social profiles
            for dom, platform in SOCIAL_PLATFORM_DOMAINS.items():
                if host == dom or host.endswith(f".{dom}"):
                    # Skip generic share intent links
                    if any(seg in lower for seg in ("/sharer", "/intent/tweet", "/share?", "share.php")):
                        continue
                    if ext_url not in social_profiles:
                        st = external_status_map.get(ext_url)
                        status_label = (
                            "Verified (Reachable)"
                            if st is not None and st < 400
                            else (
                                "Bot-protected (Likely Live)"
                                if st in BOT_PROTECTED_STATUSES
                                else (f"Broken (HTTP {st})" if st and st >= 400 else "Discovered on page")
                            )
                        )
                        social_profiles[ext_url] = {
                            "platform": platform,
                            "url": ext_url,
                            "status_code": st,
                            "status_label": status_label,
                            "is_broken": bool(st is not None and st >= 400 and st not in BOT_PROTECTED_STATUSES),
                            "found_on": p_url,
                        }
                    break

            # Directory / Review citations
            for pattern, dir_name in DIRECTORY_CITATION_DOMAINS.items():
                if pattern in lower and ext_url not in directory_citations:
                    directory_citations[ext_url] = {
                        "directory": dir_name,
                        "url": ext_url,
                        "found_on": p_url,
                    }
                    break

    same_as_unique = list(dict.fromkeys(same_as_links))
    for s_url in same_as_unique:
        lower = s_url.lower()
        for pattern, dir_name in DIRECTORY_CITATION_DOMAINS.items():
            if pattern in lower and s_url not in directory_citations:
                directory_citations[s_url] = {
                    "directory": dir_name,
                    "url": s_url,
                    "found_on": "Schema.org sameAs",
                }

    # Extract NAP (Name, Address, Phone) from LocalBusiness or Organization schema
    nap = {"name": "", "telephone": "", "address": ""}
    for sc in local_business_schemas + org_schemas:
        if not nap["name"] and sc.get("name"):
            nap["name"] = str(sc.get("name"))
        if not nap["telephone"] and sc.get("telephone"):
            nap["telephone"] = str(sc.get("telephone"))
        if not nap["address"] and sc.get("address"):
            addr = sc.get("address")
            if isinstance(addr, dict):
                parts = [
                    addr.get("streetAddress"),
                    addr.get("addressLocality"),
                    addr.get("addressRegion"),
                    addr.get("postalCode"),
                    addr.get("addressCountry"),
                ]
                nap["address"] = ", ".join(str(p) for p in parts if p)
            elif isinstance(addr, str):
                nap["address"] = addr

    return {
        "social_profiles": list(social_profiles.values()),
        "directory_citations": list(directory_citations.values()),
        "has_organization_schema": len(org_schemas) > 0,
        "has_local_business_schema": len(local_business_schemas) > 0,
        "same_as_links": same_as_unique,
        "nap": nap,
        "schema_ratings": schema_ratings,
    }


def _fetch_openpagerank(domains: list[str]) -> dict[str, dict]:
    """Fetch free official OpenPageRank Domain Rank (0-10) when OPENPAGERANK_API_KEY is configured."""
    api_key = (settings.OPENPAGERANK_API_KEY or "").strip()
    if not api_key or not domains:
        return {}

    try:
        params = [("domains[]", d) for d in domains[:10] if d]
        resp = httpx.get(
            "https://openpagerank.com/api/v1.0/getPageRank",
            params=params,
            headers={"API-OPR": api_key},
            timeout=12,
        )
        if resp.status_code != 200:
            return {}
        data = resp.json()
        out = {}
        for row in data.get("response") or []:
            dom = (row.get("domain") or "").lower()
            if dom and row.get("status_code") == 200:
                out[dom] = {
                    "page_rank_decimal": row.get("page_rank_decimal"),
                    "page_rank_integer": row.get("page_rank_integer"),
                    "global_rank": row.get("rank"),
                }
        return out
    except Exception as err:
        logger.debug("OpenPageRank lookup failed: %s", err)
        return {}


def _fetch_dataforseo_backlinks(domain: str) -> dict | None:
    """Fetch real backlink summary, anchors, and new/lost history via DataForSEO when credentials exist."""
    login = (settings.DATAFORSEO_LOGIN or "").strip()
    password = (settings.DATAFORSEO_PASSWORD or "").strip()
    if not login or not password or not domain:
        return None

    auth = (login, password)
    result = {}
    try:
        with httpx.Client(auth=auth, timeout=20) as client:
            # 1. Backlinks Summary
            sum_resp = client.post(
                "https://api.dataforseo.com/v3/backlinks/summary/live",
                json=[{"target": domain, "include_subdomains": True}],
            )
            if sum_resp.status_code == 200:
                tasks = (sum_resp.json().get("tasks") or [])
                if tasks and tasks[0].get("result"):
                    item = tasks[0]["result"][0]
                    total_bl = item.get("backlinks") or 0
                    nofollow_bl = item.get("referring_links_attributes", {}).get("nofollow") if isinstance(item.get("referring_links_attributes"), dict) else None
                    if nofollow_bl is None:
                        nofollow_bl = item.get("backlinks_nofollow")
                    dofollow_bl = (total_bl - nofollow_bl) if (total_bl is not None and nofollow_bl is not None) else None
                    result["summary"] = {
                        "total_backlinks": total_bl,
                        "referring_domains": item.get("referring_domains"),
                        "referring_main_domains": item.get("referring_main_domains"),
                        "referring_ips": item.get("referring_ips"),
                        "referring_subnets": item.get("referring_subnets"),
                        "dofollow_backlinks": dofollow_bl,
                        "nofollow_backlinks": nofollow_bl,
                        "spam_score": item.get("backlinks_spam_score"),
                        "domain_rank": item.get("rank"),
                        "broken_backlinks": item.get("broken_backlinks"),
                    }

            # 2. Anchor Text Distribution
            anc_resp = client.post(
                "https://api.dataforseo.com/v3/backlinks/anchors/live",
                json=[{"target": domain, "limit": 15, "order_by": ["backlinks,desc"]}],
            )
            if anc_resp.status_code == 200:
                tasks = anc_resp.json().get("tasks") or []
                if tasks and tasks[0].get("result") and tasks[0]["result"][0].get("items"):
                    items = tasks[0]["result"][0]["items"]
                    total_anchor_bl = sum(i.get("backlinks", 0) for i in items) or 1
                    result["anchors"] = [
                        {
                            "anchor": i.get("anchor") or "(empty / image)",
                            "backlinks": i.get("backlinks", 0),
                            "referring_domains": i.get("referring_domains", 0),
                            "share_pct": round((i.get("backlinks", 0) / total_anchor_bl) * 100, 1),
                        }
                        for i in items[:15]
                    ]

            # 3. New & Lost Backlinks (recent history)
            hist_resp = client.post(
                "https://api.dataforseo.com/v3/backlinks/history/live",
                json=[{"target": domain}],
            )
            if hist_resp.status_code == 200:
                tasks = hist_resp.json().get("tasks") or []
                if tasks and tasks[0].get("result") and tasks[0]["result"][0].get("items"):
                    hist_items = tasks[0]["result"][0]["items"]
                    latest = hist_items[-1]
                    result["new_lost"] = {
                        "period_date": latest.get("date"),
                        "new_backlinks": latest.get("new_backlinks"),
                        "lost_backlinks": latest.get("lost_backlinks"),
                        "new_referring_domains": latest.get("new_referring_domains"),
                        "lost_referring_domains": latest.get("lost_referring_domains"),
                    }
        return result if result else None
    except Exception as err:
        logger.debug("DataForSEO Backlinks API call failed for %s: %s", domain, err)
        return None


def _fetch_moz_metrics(url: str) -> dict | None:
    """Fetch Domain Authority, Page Authority, Spam Score, and Linking Root Domains via Moz API when configured."""
    access_id = (settings.MOZ_ACCESS_ID or "").strip()
    secret_key = (settings.MOZ_SECRET_KEY or "").strip()
    if not access_id or not secret_key or not url:
        return None

    try:
        resp = httpx.post(
            "https://lsapi.seomoz.com/v2/url_metrics",
            auth=(access_id, secret_key),
            json={"targets": [url]},
            timeout=15,
        )
        if resp.status_code != 200:
            return None
        rows = resp.json().get("results") or []
        if not rows:
            return None
        row = rows[0]
        return {
            "domain_authority": row.get("domain_authority"),
            "page_authority": row.get("page_authority"),
            "spam_score": row.get("spam_score"),
            "linking_root_domains": row.get("root_domains_to_root_domain"),
            "external_links": row.get("external_pages_to_root_domain"),
        }
    except Exception as err:
        logger.debug("Moz URL Metrics lookup failed for %s: %s", url, err)
        return None


GBP_LINK_MARKERS = (
    "google.com/maps", "maps.google.", "goo.gl/maps", "maps.app.goo.gl",
    "g.page/", "business.google.com", "g.co/kgs", "share.google",
)
MAPS_EMBED_MARKERS = ("google.com/maps/embed", "maps.google.com/maps?", "google.com/maps?q=")


def _detect_google_business_signals(pages: list[dict]) -> dict:
    """Free local-SEO signals found in the crawled pages (no API key needed):
    links to a Google Business Profile / Maps listing, embedded Google Maps,
    click-to-call and address links."""
    gbp_links: list[str] = []
    embed_pages: list[str] = []
    tel_numbers: list[str] = []
    for page in pages or []:
        url = page.get("url") or page.get("final_url") or ""
        for link in page.get("external_links") or []:
            low = str(link).lower()
            if any(m in low for m in GBP_LINK_MARKERS) and link not in gbp_links:
                gbp_links.append(link)
        html = str(page.get("html") or "").lower()
        if html and any(m in html for m in MAPS_EMBED_MARKERS) and url not in embed_pages:
            embed_pages.append(url)
        if html:
            start = 0
            while len(tel_numbers) < 5:
                idx = html.find('href="tel:', start)
                if idx == -1:
                    break
                end = html.find('"', idx + 10)
                num = html[idx + 10:end].strip()
                if num and num not in tel_numbers:
                    tel_numbers.append(num)
                start = end + 1
    return {
        "has_gbp_link": bool(gbp_links),
        "gbp_links": gbp_links[:5],
        "has_maps_embed": bool(embed_pages),
        "maps_embed_pages": embed_pages[:5],
        "click_to_call_numbers": tel_numbers,
        "data_source": "Crawled HTML (free on-site check)",
    }


def _fetch_google_places_reviews(brand: str, domain: str) -> dict | None:
    """Fetch real Google Business rating & review count via Google Places API when configured."""
    api_key = (settings.GOOGLE_PLACES_API_KEY or "").strip()
    if not api_key or not brand:
        return None

    try:
        resp = httpx.get(
            "https://maps.googleapis.com/maps/api/place/textsearch/json",
            params={"query": f"{brand} {domain}", "key": api_key},
            timeout=12,
        )
        if resp.status_code != 200:
            return None
        results = resp.json().get("results") or []
        if not results:
            return None
        top = results[0]
        return {
            "place_name": top.get("name"),
            "rating": top.get("rating"),
            "review_count": top.get("user_ratings_total"),
            "address": top.get("formatted_address"),
            "business_status": top.get("business_status"),
        }
    except Exception as err:
        logger.debug("Google Places lookup failed for %s: %s", brand, err)
        return None


def _fetch_public_brand_mentions(domain: str, brand: str) -> dict:
    """
    Query real, free, unauthenticated public search APIs (Hacker News Algolia & Wikipedia)
    for transparent partial brand/domain mentions. Never invents mentions.
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    mentions = []
    sources_queried = []

    try:
        with httpx.Client(timeout=8, headers={"User-Agent": settings.USER_AGENT}) as client:
            # 1. Hacker News Algolia public API (exact domain mentions)
            try:
                hn = client.get(
                    "https://hn.algolia.com/api/v1/search",
                    params={"query": domain, "hitsPerPage": 5},
                )
                if hn.status_code == 200:
                    sources_queried.append("Hacker News Algolia API")
                    data = hn.json()
                    hn_total = data.get("nbHits", 0)
                    for hit in (data.get("hits") or [])[:5]:
                        title = hit.get("title") or hit.get("story_title") or "HN mention"
                        obj_id = hit.get("objectID")
                        mentions.append({
                            "source": "Hacker News",
                            "title": title,
                            "url": f"https://news.ycombinator.com/item?id={obj_id}" if obj_id else (hit.get("url") or ""),
                            "created_at": hit.get("created_at"),
                        })
                else:
                    hn_total = None
            except Exception:
                hn_total = None

            # 2. Wikipedia Open Search API
            try:
                wiki = client.get(
                    "https://en.wikipedia.org/w/api.php",
                    params={
                        "action": "query",
                        "list": "search",
                        "srsearch": f'"{domain}"',
                        "format": "json",
                        "srlimit": 3,
                    },
                )
                if wiki.status_code == 200:
                    sources_queried.append("Wikipedia Search API")
                    wdata = (wiki.json().get("query") or {})
                    wiki_total = (wdata.get("searchinfo") or {}).get("totalhits", 0)
                    for item in (wdata.get("search") or [])[:3]:
                        title = item.get("title", "")
                        if title:
                            mentions.append({
                                "source": "Wikipedia",
                                "title": title,
                                "url": f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}",
                                "created_at": item.get("timestamp"),
                            })
                else:
                    wiki_total = None
            except Exception:
                wiki_total = None
    except Exception:
        hn_total = None
        wiki_total = None

    if not sources_queried:
        return {
            "available": False,
            "partial_coverage": True,
            "total_public_mentions": None,
            "samples": [],
            "data_source": "Public mention endpoints unreachable; full web-wide brand mentions require SerpAPI / Brand24",
            "last_updated": now_iso,
        }

    total_found = (hn_total or 0) + (wiki_total or 0)
    return {
        "available": True,
        "partial_coverage": True,
        "total_public_mentions": total_found,
        "hacker_news_hits": hn_total,
        "wikipedia_hits": wiki_total,
        "samples": mentions[:8],
        "data_source": f"{', '.join(sources_queried)} (partial public index; full web-wide monitoring requires SerpAPI / Brand24)",
        "last_updated": now_iso,
    }


def run_offpage_analysis(
    website_url: str,
    pages: list[dict] | None = None,
    external_status_map: dict[str, int | None] | None = None,
    competitors: list[str] | None = None,
    previous_snapshot: dict | None = None,
) -> dict:
    """
    Execute Off-Page SEO analysis combining real crawled site signals and
    configured external APIs. Clearly labels all unavailable external metrics.
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    domain = _clean_domain(website_url)
    brand = _brand_name_from_domain(domain)
    pages = pages or []
    external_status_map = external_status_map or {}
    clean_competitors = [
        d for d in (_clean_domain(c) for c in (competitors or []))
        if d and d != domain
    ][:5]

    # 1. Real DNS & crawled site signals
    hosting_ips = _resolve_dns_ips(domain)
    on_site = _extract_on_site_offpage_signals(website_url, pages, external_status_map)

    # 2. Real external API lookups (ONLY when credentials are configured)
    dfs_data = _fetch_dataforseo_backlinks(domain)
    moz_data = _fetch_moz_metrics(website_url)
    opr_map = _fetch_openpagerank([domain] + clean_competitors)
    opr_data = opr_map.get(domain)
    places_data = _fetch_google_places_reviews(brand, domain)
    brand_mentions = _fetch_public_brand_mentions(domain, brand)

    connected_providers = []
    if dfs_data:
        connected_providers.append("DataForSEO Backlinks API")
    if moz_data:
        connected_providers.append("Moz Links API")
    if opr_data:
        connected_providers.append("OpenPageRank API")
    if places_data:
        connected_providers.append("Google Places API")
    if brand_mentions.get("available"):
        connected_providers.append("Public Mention APIs (HN / Wikipedia)")
    if pages:
        connected_providers.append("Site Crawl (Social / Schema / NAP)")

    # 3. Assemble Backlink Profile (real API data OR explicit unavailable state)
    dfs_sum = (dfs_data or {}).get("summary") or {}
    if dfs_sum:
        total_bl = dfs_sum.get("total_backlinks")
        dofollow_bl = dfs_sum.get("dofollow_backlinks")
        nofollow_bl = dfs_sum.get("nofollow_backlinks")
        dofollow_pct = (
            round((dofollow_bl / total_bl) * 100, 1)
            if total_bl and dofollow_bl is not None
            else None
        )
        backlinks_section = {
            "available": True,
            "data_source": "DataForSEO Backlinks API",
            "last_updated": now_iso,
            "total_backlinks": total_bl,
            "referring_domains": dfs_sum.get("referring_domains"),
            "referring_ips": dfs_sum.get("referring_ips"),
            "referring_subnets": dfs_sum.get("referring_subnets"),
            "dofollow_backlinks": dofollow_bl,
            "nofollow_backlinks": nofollow_bl,
            "dofollow_ratio_pct": dofollow_pct,
            "spam_score": dfs_sum.get("spam_score"),
            "broken_backlinks": dfs_sum.get("broken_backlinks"),
        }
    elif moz_data:
        backlinks_section = {
            "available": True,
            "data_source": "Moz Links API",
            "last_updated": now_iso,
            "total_backlinks": moz_data.get("external_links"),
            "referring_domains": moz_data.get("linking_root_domains"),
            "referring_ips": None,
            "referring_subnets": None,
            "dofollow_backlinks": None,
            "nofollow_backlinks": None,
            "dofollow_ratio_pct": None,
            "spam_score": moz_data.get("spam_score"),
            "broken_backlinks": None,
            "note": "Referring IPs and dofollow/nofollow split require DataForSEO Backlinks API.",
        }
    else:
        backlinks_section = {
            "available": False,
            "data_source": "Not connected (configure DATAFORSEO_LOGIN/PASSWORD or MOZ_ACCESS_ID/SECRET_KEY in backend/.env)",
            "last_updated": now_iso,
            "total_backlinks": None,
            "referring_domains": None,
            "referring_ips": None,
            "referring_subnets": None,
            "dofollow_backlinks": None,
            "nofollow_backlinks": None,
            "dofollow_ratio_pct": None,
            "spam_score": None,
            "broken_backlinks": None,
        }

    # 4. Anchor Text Distribution
    dfs_anchors = (dfs_data or {}).get("anchors") or []
    anchor_distribution = {
        "available": bool(dfs_anchors),
        "data_source": "DataForSEO Backlinks API" if dfs_anchors else "Not connected (requires DataForSEO Backlinks API)",
        "last_updated": now_iso,
        "items": dfs_anchors,
    }

    # 5. New & Lost Backlinks
    dfs_new_lost = (dfs_data or {}).get("new_lost")
    if dfs_new_lost:
        new_lost_backlinks = {
            "available": True,
            "data_source": "DataForSEO Backlinks History API",
            "last_updated": now_iso,
            **dfs_new_lost,
        }
    elif (
        previous_snapshot
        and backlinks_section.get("available")
        and (previous_snapshot.get("backlinks") or {}).get("available")
    ):
        prev_bl = (previous_snapshot.get("backlinks") or {}).get("total_backlinks") or 0
        curr_bl = backlinks_section.get("total_backlinks") or 0
        delta = curr_bl - prev_bl
        new_lost_backlinks = {
            "available": True,
            "data_source": "Historical snapshot comparison",
            "last_updated": now_iso,
            "new_backlinks": max(0, delta),
            "lost_backlinks": max(0, -delta),
            "new_referring_domains": None,
            "lost_referring_domains": None,
        }
    else:
        new_lost_backlinks = {
            "available": False,
            "data_source": "Not connected (requires DataForSEO Backlinks API)",
            "last_updated": now_iso,
            "new_backlinks": None,
            "lost_backlinks": None,
            "new_referring_domains": None,
            "lost_referring_domains": None,
        }

    # 6. Domain & Page Authority
    authority_sources = []
    if moz_data:
        authority_sources.append("Moz Links API")
    if opr_data:
        authority_sources.append("OpenPageRank API")
    if dfs_sum.get("domain_rank") is not None:
        authority_sources.append("DataForSEO Rank")

    authority_section = {
        "available": bool(authority_sources),
        "data_source": ", ".join(authority_sources) if authority_sources else "Not connected (configure OPENPAGERANK_API_KEY, MOZ_ACCESS_ID/SECRET_KEY, or DATAFORSEO)",
        "last_updated": now_iso,
        "domain_authority": (moz_data or {}).get("domain_authority"),
        "page_authority": (moz_data or {}).get("page_authority"),
        "open_page_rank": (opr_data or {}).get("page_rank_decimal"),
        "global_rank": (opr_data or {}).get("global_rank"),
        "dataforseo_rank": dfs_sum.get("domain_rank"),
    }

    # 7. Competitor Backlink & Authority Comparison
    competitor_rows = []
    comp_provider = None
    if clean_competitors:
        if settings.DATAFORSEO_LOGIN and settings.DATAFORSEO_PASSWORD:
            comp_provider = "DataForSEO Backlinks API"
            for comp in clean_competitors:
                c_dfs = _fetch_dataforseo_backlinks(comp)
                c_sum = (c_dfs or {}).get("summary") or {}
                competitor_rows.append({
                    "domain": comp,
                    "available": bool(c_sum),
                    "total_backlinks": c_sum.get("total_backlinks"),
                    "referring_domains": c_sum.get("referring_domains"),
                    "domain_rank": c_sum.get("domain_rank"),
                    "open_page_rank": (opr_map.get(comp) or {}).get("page_rank_decimal"),
                    "spam_score": c_sum.get("spam_score"),
                })
        elif opr_map:
            comp_provider = "OpenPageRank API"
            for comp in clean_competitors:
                c_opr = opr_map.get(comp) or {}
                competitor_rows.append({
                    "domain": comp,
                    "available": bool(c_opr),
                    "total_backlinks": None,
                    "referring_domains": None,
                    "domain_rank": None,
                    "open_page_rank": c_opr.get("page_rank_decimal"),
                    "spam_score": None,
                })
        elif settings.MOZ_ACCESS_ID and settings.MOZ_SECRET_KEY:
            comp_provider = "Moz Links API"
            for comp in clean_competitors:
                c_moz = _fetch_moz_metrics(f"https://{comp}") or {}
                competitor_rows.append({
                    "domain": comp,
                    "available": bool(c_moz),
                    "total_backlinks": c_moz.get("external_links"),
                    "referring_domains": c_moz.get("linking_root_domains"),
                    "domain_rank": c_moz.get("domain_authority"),
                    "open_page_rank": None,
                    "spam_score": c_moz.get("spam_score"),
                })
        else:
            for comp in clean_competitors:
                competitor_rows.append({
                    "domain": comp,
                    "available": False,
                    "total_backlinks": None,
                    "referring_domains": None,
                    "domain_rank": None,
                    "open_page_rank": None,
                    "spam_score": None,
                })

    competitor_comparison = {
        "available": bool(comp_provider and any(r.get("available") for r in competitor_rows)),
        "requested_competitors": clean_competitors,
        "data_source": comp_provider or "Not connected (requires DataForSEO, Moz, or OpenPageRank API)",
        "last_updated": now_iso,
        "items": competitor_rows,
    }

    # 8. Social Shares, Profiles & Brand Mentions
    social_section = {
        "profiles": on_site["social_profiles"],
        "profiles_count": len(on_site["social_profiles"]),
        "same_as_count": len(on_site["same_as_links"]),
        "profiles_data_source": "Crawled website HTML & HTTP status checks",
        "social_shares": {
            "available": False,
            "total_shares": None,
            "data_source": "Unavailable (social networks restrict public share-count APIs; requires Facebook Graph / SharedCount token)",
            "last_updated": now_iso,
        },
        "brand_mentions": brand_mentions,
    }

    # 9. Local Citations & Reviews
    reviews_available = bool(places_data or on_site["schema_ratings"])
    if places_data:
        reviews_source = "Google Places API"
        rating_val = places_data.get("rating")
        review_cnt = places_data.get("review_count")
    elif on_site["schema_ratings"]:
        reviews_source = "On-site Schema.org aggregateRating"
        rating_val = on_site["schema_ratings"][0].get("rating_value")
        review_cnt = on_site["schema_ratings"][0].get("review_count")
    else:
        reviews_source = "Not connected (configure GOOGLE_PLACES_API_KEY in backend/.env for live Google reviews)"
        rating_val = None
        review_cnt = None

    gbp_signals = _detect_google_business_signals(pages)
    local_citations_section = {
        "google_business": gbp_signals,
        "google_places_connected": bool(places_data),
        "nap": on_site["nap"],
        "has_local_business_schema": on_site["has_local_business_schema"],
        "has_organization_schema": on_site["has_organization_schema"],
        "directory_citations": on_site["directory_citations"],
        "directory_citations_data_source": "Crawled HTML & Schema.org sameAs (third-party directory verification requires Google Places / BrightLocal API)",
        "reviews": {
            "available": reviews_available,
            "rating": rating_val,
            "review_count": review_cnt,
            "place_name": (places_data or {}).get("place_name"),
            "address": (places_data or {}).get("address") or on_site["nap"].get("address"),
            "data_source": reviews_source,
            "last_updated": now_iso,
        },
    }

    # 10. Generate ONLY real, verifiable Off-Page SEO issues (never fabricated!)
    issues = []

    broken_socials = [p for p in on_site["social_profiles"] if p.get("is_broken")]
    if broken_socials:
        issues.append({
            "title": "Broken official social profile link(s)",
            "category": "Off-Page SEO",
            "pillar": "off_page",
            "scope": "website",
            "severity": "Medium",
            "page_url": broken_socials[0].get("found_on") or website_url,
            "affected_pages": list(dict.fromkeys(p.get("found_on") or website_url for p in broken_socials)),
            "affected_count": len(broken_socials),
            "current_value": ", ".join(f"{p['platform']} (HTTP {p['status_code']})" for p in broken_socials[:4]),
            "explanation": "Official social profile links returning 404/5xx errors weaken brand authority signals and send visitors to dead social channels.",
            "description": f"{len(broken_socials)} linked social profile(s) returned HTTP errors.",
            "suggested_fix": "Update broken social profile URLs in your site header/footer to active official brand profiles or remove discontinued channels.",
            "affected_links": [{"url": p["url"], "type": f"{p['platform']} HTTP {p['status_code']}"} for p in broken_socials[:10]],
        })

    if pages and not on_site["social_profiles"]:
        issues.append({
            "title": "No official social media profiles linked",
            "category": "Off-Page SEO",
            "pillar": "off_page",
            "scope": "website",
            "severity": "Low",
            "page_url": website_url,
            "affected_pages": [website_url],
            "affected_count": 1,
            "current_value": "0 social profile links found across crawled pages",
            "explanation": "Linking verified brand profiles (LinkedIn, X, Facebook, Instagram, YouTube) helps search engines connect your website to your broader brand entity.",
            "description": "No official social profile links were detected on the website.",
            "suggested_fix": "Add links to your official brand social channels in the footer and reference them inside Organization Schema.org sameAs.",
        })

    if pages and not on_site["has_organization_schema"]:
        issues.append({
            "title": "Missing Organization / Brand entity Schema.org markup",
            "category": "Off-Page SEO",
            "pillar": "off_page",
            "scope": "website",
            "severity": "Low",
            "page_url": website_url,
            "affected_pages": [website_url],
            "affected_count": 1,
            "current_value": "0 Organization JSON-LD entities detected",
            "explanation": "Organization Schema with sameAs links connects your website to your social profiles, Wikipedia/directory listings, and Google Knowledge Graph.",
            "description": "No Organization Schema.org entity was found.",
            "suggested_fix": "Add Organization JSON-LD on your homepage with name, url, logo, contactPoint, and sameAs URLs pointing to verified social/directory profiles.",
        })
    elif pages and not on_site["same_as_links"]:
        issues.append({
            "title": "Organization Schema missing sameAs brand citations",
            "category": "Off-Page SEO",
            "pillar": "off_page",
            "scope": "website",
            "severity": "Info",
            "page_url": website_url,
            "affected_pages": [website_url],
            "affected_count": 1,
            "current_value": "sameAs array absent from Organization JSON-LD",
            "explanation": "Adding sameAs URLs inside Organization JSON-LD explicitly confirms your official social and business directory profiles to search engines.",
            "description": "Organization Schema does not declare sameAs links.",
            "suggested_fix": "Include a sameAs array in your Organization JSON-LD listing official social and directory URLs.",
        })

    if pages and not on_site["has_local_business_schema"] and not (on_site["nap"]["address"] and on_site["nap"]["telephone"]):
        issues.append({
            "title": "Missing LocalBusiness / NAP structured citation data",
            "category": "Off-Page SEO",
            "pillar": "off_page",
            "scope": "website",
            "severity": "Info",
            "page_url": website_url,
            "affected_pages": [website_url],
            "affected_count": 1,
            "current_value": "No LocalBusiness Schema or complete NAP (Name, Address, Phone)",
            "explanation": "Consistent Name, Address, and Phone (NAP) structured markup improves local pack rankings and directory citation matching.",
            "description": "No LocalBusiness NAP structured data was detected.",
            "suggested_fix": "If you serve local customers, add LocalBusiness JSON-LD with consistent name, streetAddress, telephone, and openingHours matching Google Business Profile.",
        })

    if pages and not gbp_signals["has_gbp_link"] and not gbp_signals["has_maps_embed"]:
        issues.append({
            "title": "No Google Business Profile or Google Maps link found",
            "category": "Off-Page SEO",
            "pillar": "off_page",
            "scope": "website",
            "severity": "Low",
            "page_url": website_url,
            "affected_pages": [website_url],
            "affected_count": 1,
            "current_value": "No link to a Google Business Profile / Maps listing and no embedded Google Map",
            "explanation": "Linking your website to your Google Business Profile (and embedding your map on the contact page) helps Google connect your site to your local listing, which supports local pack rankings.",
            "description": "No Google Business Profile or Google Maps link/embed was detected on the crawled pages.",
            "suggested_fix": "If you serve customers locally: create/claim your Google Business Profile, link to it from your footer or contact page, and embed your Google Map on the contact page. Use the same name, address and phone everywhere.",
        })

    # Real backlink/authority issues ONLY when external backlink data is actually available
    if backlinks_section.get("available"):
        spam = backlinks_section.get("spam_score")
        if isinstance(spam, (int, float)) and spam >= 30:
            issues.append({
                "title": "Elevated backlink spam score detected",
                "category": "Off-Page SEO",
                "pillar": "off_page",
                "scope": "website",
                "severity": "High" if spam >= 60 else "Medium",
                "page_url": website_url,
                "affected_pages": [website_url],
                "affected_count": 1,
                "current_value": f"Spam Score: {spam} ({backlinks_section['data_source']})",
                "explanation": "A high backlink spam score indicates potentially toxic or low-quality referring domains linking to your site.",
                "description": f"Measured backlink spam score is {spam}.",
                "suggested_fix": "Audit referring domains, request removal of spammy links, and submit a disavow file only for clearly manipulative backlinks.",
            })

        ref_doms = backlinks_section.get("referring_domains")
        if isinstance(ref_doms, int) and ref_doms < 10:
            issues.append({
                "title": "Low referring domain count",
                "category": "Off-Page SEO",
                "pillar": "off_page",
                "scope": "website",
                "severity": "Medium",
                "page_url": website_url,
                "affected_pages": [website_url],
                "affected_count": 1,
                "current_value": f"{ref_doms} referring domain(s) ({backlinks_section['data_source']})",
                "explanation": "Having very few unique referring domains limits domain authority and competitiveness for commercial keywords.",
                "description": f"Only {ref_doms} referring domain(s) detected.",
                "suggested_fix": "Build editorial backlinks through digital PR, industry directories, case studies, and authoritative guest contributions.",
            })

        df_pct = backlinks_section.get("dofollow_ratio_pct")
        if isinstance(df_pct, (int, float)) and df_pct < 30:
            issues.append({
                "title": "Low dofollow backlink ratio",
                "category": "Off-Page SEO",
                "pillar": "off_page",
                "scope": "website",
                "severity": "Low",
                "page_url": website_url,
                "affected_pages": [website_url],
                "affected_count": 1,
                "current_value": f"Dofollow share: {df_pct}% ({backlinks_section['data_source']})",
                "explanation": "Most inbound backlinks are marked nofollow, limiting PageRank transfer from external websites.",
                "description": f"Only {df_pct}% of backlinks are dofollow.",
                "suggested_fix": "Focus link outreach on editorial placements, resource pages, and partner mentions that pass standard dofollow equity.",
            })

    # 11. Honest Off-Page Score (NEVER invented when external APIs are missing!)
    external_authority_connected = bool(backlinks_section.get("available") or authority_section.get("available"))
    if external_authority_connected:
        base_score = 70
        if isinstance(authority_section.get("domain_authority"), (int, float)):
            base_score = round(authority_section["domain_authority"])
        elif isinstance(authority_section.get("open_page_rank"), (int, float)):
            base_score = round(min(100, authority_section["open_page_rank"] * 10))
        elif isinstance(backlinks_section.get("referring_domains"), int):
            rd = backlinks_section["referring_domains"]
            base_score = min(95, 35 + min(60, rd))

        if isinstance(backlinks_section.get("spam_score"), (int, float)) and backlinks_section["spam_score"] >= 30:
            base_score = max(0, base_score - int(backlinks_section["spam_score"] * 0.3))
        if broken_socials:
            base_score = max(0, base_score - 5)

        offpage_score = max(0, min(100, base_score))
        offpage_grade = get_seo_grade(offpage_score)
        score_status = "measured"
        score_note = f"Calculated from live external metrics ({', '.join(authority_sources or [backlinks_section['data_source']])})."
    else:
        offpage_score = None
        offpage_grade = "External API Required"
        score_status = "unavailable"
        score_note = (
            "Off-Page score is not fabricated because no external backlink/authority API "
            "(OpenPageRank, Moz, or DataForSEO) is currently configured in backend/.env."
        )

    severity_counts = {
        "critical": sum(1 for i in issues if i["severity"] == "Critical"),
        "high": sum(1 for i in issues if i["severity"] == "High"),
        "medium": sum(1 for i in issues if i["severity"] == "Medium"),
        "low": sum(1 for i in issues if i["severity"] == "Low"),
        "info": sum(1 for i in issues if i["severity"] == "Info"),
    }

    return {
        "domain": domain,
        "brand": brand,
        "score": offpage_score,
        "grade": offpage_grade,
        "score_status": score_status,
        "score_note": score_note,
        "last_updated": now_iso,
        "connected_providers": connected_providers,
        "provider_status": {
            "dataforseo": bool(dfs_data),
            "moz": bool(moz_data),
            "openpagerank": bool(opr_data),
            "google_places": bool(places_data),
            "public_mentions": bool(brand_mentions.get("available")),
        },
        "domain_signals": {
            "domain": domain,
            "hosting_ips": hosting_ips,
            "is_https": website_url.lower().startswith("https://"),
            "data_source": "Live DNS resolution",
            "last_updated": now_iso,
        },
        "backlinks": backlinks_section,
        "authority": authority_section,
        "anchor_distribution": anchor_distribution,
        "new_lost_backlinks": new_lost_backlinks,
        "competitor_comparison": competitor_comparison,
        "social_and_brand": social_section,
        "local_citations": local_citations_section,
        "issues": issues,
        "severity_counts": severity_counts,
    }
