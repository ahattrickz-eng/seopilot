/** Pure helpers that turn one saved audit into the numbers and tables shown in the SEO report. */

export const SEVERITIES = ["Critical", "High", "Medium", "Low", "Info"];

export const CATEGORY_SCORES = [
  ["on_page", "On-Page"],
  ["content", "Content"],
  ["technical", "Technical"],
  ["image", "Images"],
  ["link", "Links"],
  ["advanced", "Advanced"],
  ["mobile", "Mobile"],
  ["performance", "Performance"],
];

const isNumber = (v) => typeof v === "number" && Number.isFinite(v);

/** True when the page opened normally, so its title, meta and content can be judged. */
export const pageOpened = (p) => isNumber(p?.status_code) && p.status_code >= 200 && p.status_code < 400;

export const urlKey = (u) => String(u || "").trim().replace(/\/+$/, "").toLowerCase();

export function shortPath(rawUrl, max = 42) {
  let text = String(rawUrl || "");
  try {
    const u = new URL(rawUrl);
    text = u.pathname === "/" && !u.search ? "/ (Home)" : u.pathname + u.search;
  } catch {
    /* keep the raw text */
  }
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

/** All pages an issue touches, without duplicates. */
export function issuePages(issue) {
  const seen = new Map();
  [...(issue?.affected_pages || []), issue?.page_url].forEach((u) => {
    if (typeof u === "string" && u.trim() && !seen.has(urlKey(u))) seen.set(urlKey(u), u.trim());
  });
  return [...seen.values()];
}

export const issuePageCount = (issue) =>
  Math.max(Number(issue?.affected_pages_count ?? issue?.affected_count ?? 0) || 0, issuePages(issue).length);

export const issueFix = (issue) =>
  issue?.suggested_fix || issue?.recommendation || issue?.suggestion || "";

export function filterIssues(issues, severity = "All", category = "All") {
  return (issues || []).filter(
    (i) =>
      (severity === "All" || i.severity === severity) && (category === "All" || i.category === category)
  );
}

function median(values) {
  if (!values.length) return null;
  const s = [...values].sort((a, b) => a - b);
  const mid = Math.floor(s.length / 2);
  return Math.round(s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2);
}

function brokenLinks(issues) {
  const urls = new Set();
  (issues || []).forEach((i) => {
    if (!/broken (internal|external)/i.test(String(i.title || ""))) return;
    (i.affected_links || []).forEach((l) => {
      const u = typeof l === "string" ? l : l?.url;
      if (u) urls.add(u);
    });
  });
  return urls.size;
}

/** Headline numbers. Saved values win, so the report, history and PDF always agree. */
export function buildMetrics(report, pages = []) {
  const issues = report?.issues || [];
  const summary = report?.summary || {};
  const crawl = report?.crawl_stats || {};
  const opened = pages.filter(pageOpened);
  const times = (key) => opened.map((p) => p[key]).filter(isNumber);
  const crawled = report?.total_pages_crawled ?? crawl.crawled_urls ?? report?.pages_scanned ?? pages.length;
  const count = (level) => issues.filter((i) => i.severity === level).length;

  return {
    score: Number(report?.score ?? 0),
    grade: report?.grade || "Audited",
    pagesCrawled: crawled,
    discovered: crawl.discovered_urls ?? crawled,
    failed: crawl.failed_urls ?? 0,
    issues: report?.seo_errors ?? summary.total_issues ?? issues.length,
    critical: count("Critical"),
    high: count("High"),
    missingMeta:
      report?.missing_meta_descriptions ?? opened.filter((p) => !p.meta_description_length).length,
    brokenLinks: report?.broken_links ?? brokenLinks(issues),
    ttfbMs: report?.median_ttfb_ms ?? summary.median_ttfb_ms ?? median(times("ttfb_ms")),
    loadMs: median(times("load_time_ms")) ?? report?.avg_load_time_ms ?? null,
    performance: categoryScores(report).find((c) => c.key === "performance")?.score ?? null,
    modulesScore: report?.optimization_modules?.overall_score ?? null,
    organicTraffic: report?.organic_traffic ?? null,
  };
}

export function categoryScores(report) {
  const scores = report?.on_page_seo?.category_scores || report?.category_scores || {};
  return CATEGORY_SCORES.filter(([key]) => isNumber(scores[key])).map(([key, name]) => ({
    key,
    name,
    score: scores[key],
  }));
}

export const byOldest = (a, b) => new Date(a.created_at || 0) - new Date(b.created_at || 0);

/** Change against the audit that ran just before the one on screen (not just the newest two). */
export function compareWithPrevious(history, reportId) {
  const list = [...(history || [])].sort(byOldest);
  const at = list.findIndex((h) => h.id === reportId);
  if (at < 1) return null;
  const now = list[at];
  const before = list[at - 1];
  return {
    date: before.created_at,
    score: Number(now.score ?? 0) - Number(before.score ?? 0),
    issues: Number(now.seo_errors ?? 0) - Number(before.seo_errors ?? 0),
  };
}

/** One row per crawled page, with the issues that match the active filters. */
export function buildPageRows(pages, issues, filtered = false) {
  const map = new Map();
  // Whole-site issues (sitemap, local business...) are not the fault of one page
  (issues || [])
    .filter((i) => i.scope !== "website")
    .forEach((i) =>
      issuePages(i).forEach((u) => {
        const k = urlKey(u);
        if (!map.has(k)) map.set(k, []);
        map.get(k).push(i);
      })
    );
  return (pages || []).map((p) => {
    const matched = map.get(urlKey(p.url)) || [];
    return {
      ...p,
      opened: pageOpened(p),
      matched,
      issues_shown: filtered ? matched.length : p.issue_count ?? matched.length,
    };
  });
}

/** Words used most across the site (pages that did not open are left out). */
export function buildKeywords(pages) {
  const map = new Map();
  (pages || []).filter(pageOpened).forEach((p) =>
    (p.top_keywords || []).forEach((k) => {
      if (!k?.keyword) return;
      const row = map.get(k.keyword) || { keyword: k.keyword, uses: 0, pages: 0, best: 0, topPage: "" };
      const uses = Number(k.count) || 0;
      row.uses += uses;
      row.pages += 1;
      if (uses > row.best) {
        row.best = uses;
        row.topPage = p.url;
      }
      map.set(k.keyword, row);
    })
  );
  return [...map.values()].sort((a, b) => b.uses - a.uses || a.keyword.localeCompare(b.keyword));
}

export function moduleResults(report) {
  return Object.entries(report?.optimization_modules?.results || {}).map(([id, m]) => ({
    ...m,
    id,
    checks: m.checks || [],
  }));
}

/** Off-site facts as simple rows. status: good | bad | info | off (no data source linked). */
export function offPageSignals(report) {
  const off = report?.off_page_seo || {};
  const summary = report?.summary || {};
  const cwv = report?.on_page_seo?.cwv || {};
  const m = cwv.available ? cwv.metrics || {} : {};
  const links = off.backlinks || {};
  const auth = off.authority || {};
  const brand = off.social_and_brand || {};
  const local = off.local_citations || {};
  const gbp = local.google_business || {};
  const nap = local.nap || {};
  const reviews = local.reviews || {};
  const rows = [];

  const add = (group, name, value, status = "info") =>
    rows.push({ group, name, value: value ?? null, status: value == null || value === "" ? "off" : status });
  const yesNo = (group, name, flag, yes = "Found", no = "Not found") => {
    if (flag == null) return;
    rows.push({ group, name, value: flag ? yes : no, status: flag ? "good" : "bad" });
  };
  const limit = (group, name, v, good, unit = "") =>
    add(group, name, isNumber(v) ? `${unit === "ms" ? Math.round(v) : v}${unit && ` ${unit}`}` : null, v <= good ? "good" : "bad");

  yesNo("Site setup", "HTTPS", off.domain_signals?.is_https, "Yes", "No");
  yesNo("Site setup", "robots.txt", summary.robots_txt_found);
  yesNo("Site setup", "XML sitemap", summary.sitemap_found);

  const speed = "Google speed test (mobile)";
  add(speed, "Performance score", isNumber(m.performance_score) ? `${m.performance_score}/100` : null, m.performance_score >= 90 ? "good" : "bad");
  limit(speed, "Largest Contentful Paint", m.lcp_ms, 2500, "ms");
  limit(speed, "Interaction to Next Paint", m.inp_ms, 200, "ms");
  limit(speed, "Cumulative Layout Shift", m.cls, 0.1);

  const bl = "Backlinks and authority";
  add(bl, "Total backlinks", links.total_backlinks);
  add(bl, "Referring domains", links.referring_domains);
  add(bl, "Domain authority", auth.domain_authority ?? auth.open_page_rank ?? auth.dataforseo_rank);
  add(bl, "Spam score", links.spam_score);

  const loc = "Local business";
  yesNo(loc, "Google Business Profile link", gbp.has_gbp_link);
  yesNo(loc, "Google Map on the site", gbp.has_maps_embed);
  yesNo(loc, "Click-to-call phone", gbp.click_to_call_numbers && gbp.click_to_call_numbers.length > 0);
  yesNo(loc, "LocalBusiness schema", local.has_local_business_schema);
  yesNo(loc, "Organization schema", local.has_organization_schema);
  if (local.nap) {
    yesNo(loc, "Business name in schema", Boolean(nap.name), nap.name, "Missing");
    yesNo(loc, "Address in schema", Boolean(nap.address), nap.address, "Missing");
    yesNo(loc, "Phone in schema", Boolean(nap.telephone), nap.telephone, "Missing");
  }
  add(loc, "Google rating", reviews.rating != null ? `${reviews.rating} (${reviews.review_count ?? 0} reviews)` : null);

  const mentions = brand.brand_mentions || {};
  if (mentions.available) {
    add("Brand mentions", "Wikipedia results", mentions.wikipedia_hits);
    add("Brand mentions", "Hacker News results", mentions.hacker_news_hits);
  }
  return rows;
}

export const socialProfiles = (report) => report?.off_page_seo?.social_and_brand?.profiles || [];
