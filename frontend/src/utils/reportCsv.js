import {
  byOldest,
  categoryScores,
  issueFix,
  issuePageCount,
  issuePages,
  moduleResults,
  offPageSignals,
  pageOpened,
  socialProfiles,
} from "./reportData";

/** Local "YYYY-MM-DD HH:MM:SS", a date format that analytics and spreadsheet tools read by themselves. */
export function csvDate(value) {
  const d = new Date(value || NaN);
  if (Number.isNaN(d.getTime())) return "";
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

function cell(value) {
  if (value === null || value === undefined) return "";
  if (typeof value === "number") return Number.isFinite(value) ? String(value) : "";
  if (typeof value === "boolean") return value ? "true" : "false";
  let text = String(value).replace(/\s+/g, " ").trim();
  // Page titles come from the audited site: never let a spreadsheet run one as a formula
  if (/^[=+\-@]/.test(text)) text = `'${text}`;
  return /[",]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export const toCsv = (columns, rows) =>
  [columns, ...rows].map((r) => r.map(cell).join(",")).join("\r\n");

/** Every table of the report, ready to load into Insights Studio or a spreadsheet. */
export function buildDatasets(report, pages = [], history = []) {
  if (!report) return [];
  const site = report.website_url || "";
  const date = csvDate(report.created_at);
  const base = ["website", "audit_date"];
  const row = (...cells) => [site, date, ...cells];
  const issues = report.issues || [];

  const sets = [
    {
      id: "audit-history",
      name: "Audit history",
      about: "One row per audit: score, issues, speed. Use it for trend charts.",
      columns: [...base, "score", "grade", "modules_score", "pages_crawled", "seo_issues", "critical_and_high_issues", "missing_meta_descriptions", "broken_links", "median_ttfb_ms"],
      rows: [...history].sort(byOldest).map((h) => [
        h.website_url || site, csvDate(h.created_at), h.score, h.grade, h.module_score, h.total_pages_crawled,
        h.seo_errors, h.critical_issues, h.missing_meta_descriptions, h.broken_links, h.median_ttfb_ms,
      ]),
    },
    {
      id: "category-scores",
      name: "Category scores",
      about: "Score out of 100 for each SEO category.",
      columns: [...base, "category", "score"],
      rows: categoryScores(report).map((c) => row(c.name, c.score)),
    },
    {
      id: "issues",
      name: "Issues and fixes",
      about: "One row per issue with severity, pages hit and how to fix it.",
      columns: [...base, "issue", "severity", "category", "area", "scope", "affected_pages", "found_value", "why_it_matters", "how_to_fix"],
      rows: issues.map((i) => row(
        i.title, i.severity, i.category, i.pillar === "off_page" ? "Off-page" : "On-page", i.scope,
        issuePageCount(i), i.current_value, i.explanation || i.description, issueFix(i)
      )),
    },
    {
      id: "issues-by-page",
      name: "Issues by page",
      about: "One row for every issue on every page. Use it to filter by URL.",
      columns: [...base, "page_url", "issue", "severity", "category"],
      rows: issues.flatMap((i) => issuePages(i).map((u) => row(u, i.title, i.severity, i.category))),
    },
    {
      id: "pages",
      name: "Pages",
      about: "One row per page: status, score, speed, content, images and links.",
      columns: [...base, "page_url", "status_code", "score", "issues", "ttfb_ms", "load_time_ms", "html_size_kb", "title", "title_length", "meta_description", "meta_description_length", "h1_count", "h2_count", "word_count", "images", "images_missing_alt", "internal_links", "external_links", "redirects", "click_depth", "canonical", "has_schema", "has_open_graph", "is_mobile_ready", "is_noindex"],
      rows: pages.map((p) => row(
        p.url, p.status_code, p.score, p.issue_count, p.ttfb_ms, p.load_time_ms, p.html_size_kb, p.title, p.title_length,
        p.meta_description, p.meta_description_length, p.h1_count, p.h2_count, p.word_count, p.images_count,
        p.missing_alt_count, p.internal_links_count, p.external_links_count, p.redirect_hops, p.depth, p.canonical,
        p.has_schema, p.has_og, p.has_viewport, p.is_noindex
      )),
    },
    {
      id: "keywords",
      name: "Keywords by page",
      about: "Words each page uses most. These are not Google rankings.",
      columns: [...base, "page_url", "keyword", "uses", "density_pct"],
      rows: pages.filter(pageOpened).flatMap((p) =>
        (p.top_keywords || []).map((k) => row(p.url, k.keyword, k.count, k.density_pct))
      ),
    },
    {
      id: "modules",
      name: "Optimization modules",
      about: "Every check of SEO, GEO, AEO and the other modules in this audit.",
      columns: [...base, "module", "module_score", "check", "result", "detail", "how_to_fix", "affected"],
      rows: moduleResults(report).flatMap((m) =>
        m.checks.map((c) => row(m.short || m.id, m.score, c.title, c.status, c.detail, c.fix, c.affected))
      ),
    },
    {
      id: "off-page",
      name: "Off-page and local",
      about: "Site setup, backlinks, local business and social profiles.",
      columns: [...base, "group", "item", "value", "status"],
      rows: [
        ...offPageSignals(report).map((s) => row(s.group, s.name, s.value, s.status === "off" ? "not connected" : s.status)),
        ...socialProfiles(report).map((p) => row("Social profiles", p.platform, p.url, p.is_broken ? "bad" : "good")),
      ],
    },
  ];
  return sets;
}

export function downloadCsv(dataset, websiteUrl) {
  let host = "website";
  try {
    host = new URL(websiteUrl).hostname.replace(/^www\./, "").replace(/[^a-z0-9]+/gi, "-").toLowerCase();
  } catch {
    /* keep the default name */
  }
  const url = URL.createObjectURL(
    new Blob([toCsv(dataset.columns, dataset.rows)], { type: "text/csv;charset=utf-8" })
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = `${host}-${dataset.id}.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
