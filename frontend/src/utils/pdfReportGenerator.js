import { jsPDF } from "jspdf";
import autoTable from "jspdf-autotable";

import { buildKeywords, buildMetrics, moduleResults, pageOpened } from "./reportData";

function safeSlug(url) {
  try {
    const host = new URL(url).hostname.replace(/^www\./, "");
    return host.replace(/[^a-z0-9]+/gi, "-").replace(/^-+|-+$/g, "").toLowerCase() || "website";
  } catch {
    return "website";
  }
}

function toAscii(text) {
  return String(text ?? "")
    .replace(/[\u2013\u2014]/g, "-")
    .replace(/[\u2018\u2019]/g, "'")
    .replace(/[\u201C\u201D]/g, '"')
    .replace(/\u00B7/g, "|")
    .replace(/[^\x20-\x7E\n\r\t]/g, " ");
}

function normalizeSeverity(sev) {
  const val = String(sev || "Low").toLowerCase();
  if (val === "critical") return "Critical";
  if (val === "high") return "High";
  if (val === "medium" || val === "warning") return "Medium";
  if (val === "info") return "Info";
  return "Low";
}

function consolidateForPdf(issues) {
  if (!Array.isArray(issues)) return [];

  const groups = new Map();
  issues.forEach((raw) => {
    if (!raw || typeof raw !== "object") return;
    const title = toAscii(raw.title || raw.issue || raw.name || "SEO issue");
    const category = toAscii(raw.category || "Technical SEO");
    const severity = normalizeSeverity(raw.severity || raw.priority);
    const key = `${title}|${category}|${severity}`;

    const pages = [];
    if (Array.isArray(raw.affected_pages)) {
      raw.affected_pages.forEach((p) => {
        if (typeof p === "string" && p.trim()) pages.push(p.trim());
      });
    }
    if (typeof raw.page_url === "string" && raw.page_url.trim()) {
      pages.push(raw.page_url.trim());
    }

    if (!groups.has(key)) {
      groups.set(key, {
        title,
        category,
        severity,
        affected_pages: Array.from(new Set(pages)),
        current_value: raw.current_value ? toAscii(raw.current_value) : "",
        explanation: toAscii(raw.explanation || raw.description || ""),
        suggested_fix: toAscii(
          raw.suggested_fix ||
            raw.recommendation ||
            raw.suggestion ||
            "Review and optimize this element."
        ),
      });
    } else {
      const existing = groups.get(key);
      pages.forEach((p) => {
        if (!existing.affected_pages.includes(p)) {
          existing.affected_pages.push(p);
        }
      });
    }
  });

  const order = { Critical: 0, High: 1, Medium: 2, Low: 3, Info: 4 };
  return Array.from(groups.values()).sort((a, b) => {
    const diff = (order[a.severity] ?? 5) - (order[b.severity] ?? 5);
    if (diff !== 0) return diff;
    return b.affected_pages.length - a.affected_pages.length;
  });
}

const NAVY = [10, 22, 40];
const NOT_CONNECTED = "Not connected";

function fmt(value, suffix = "") {
  if (value === null || value === undefined || value === "") return "N/A";
  return `${toAscii(String(value))}${suffix}`;
}

function cwvRating(value, good, poor) {
  if (typeof value !== "number") return "N/A";
  if (value <= good) return "Good";
  if (value <= poor) return "Needs improvement";
  return "Poor";
}

/** Starts a titled section, adding a page when there is not enough room. Returns the table startY. */
function sectionTitle(doc, title, subtitle, layout, minSpace = 140) {
  const { margin, pageHeight } = layout;
  let y = (doc.lastAutoTable?.finalY || 90) + 30;
  if (y > pageHeight - minSpace) {
    doc.addPage();
    y = 56;
  }
  doc.setFont("helvetica", "bold");
  doc.setFontSize(13);
  doc.setTextColor(...NAVY);
  doc.text(title, margin, y);
  let next = y + 8;
  if (subtitle) {
    doc.setFont("helvetica", "normal");
    doc.setFontSize(8.5);
    doc.setTextColor(100, 116, 139);
    const lines = doc.splitTextToSize(toAscii(subtitle), layout.pageWidth - margin * 2);
    doc.text(lines, margin, y + 14);
    next = y + 14 + lines.length * 10;
  }
  return next;
}

function kvTable(doc, startY, rows, layout, head = ["Metric", "Value", "Status / Source"]) {
  autoTable(doc, {
    startY,
    margin: { left: layout.margin, right: layout.margin, bottom: 44 },
    head: [head],
    body: rows.map((r) => r.map((c) => toAscii(String(c ?? "N/A")))),
    theme: "grid",
    headStyles: { fillColor: NAVY, textColor: [255, 255, 255], fontStyle: "bold", fontSize: 8.5, cellPadding: 7 },
    bodyStyles: { fontSize: 8.5, textColor: [30, 41, 59], cellPadding: 6, valign: "top", overflow: "linebreak" },
    alternateRowStyles: { fillColor: [248, 250, 254] },
    columnStyles: { 0: { cellWidth: 150, fontStyle: "bold" }, 1: { cellWidth: 130 } },
    didParseCell: (h) => {
      if (h.section !== "body" || h.column.index !== 2) return;
      const v = String(h.cell.raw || "");
      if (/^(Good|Yes|Connected)/.test(v)) h.cell.styles.textColor = [5, 150, 105];
      else if (/^(Poor|No\b|Missing)/.test(v)) h.cell.styles.textColor = [220, 38, 38];
      else if (/^(Needs improvement|Not connected)/.test(v)) h.cell.styles.textColor = [217, 119, 6];
    },
  });
}

/** The 10 optimization modules: one score table, then every check that still needs work. */
function addModuleSections(doc, report, layout) {
  const modules = moduleResults(report);
  if (!modules.length) return;
  const overall = report.optimization_modules?.overall_score;
  let y = sectionTitle(doc, "Optimization modules", overall != null ? `Modules score: ${overall}/100` : "", layout);
  kvTable(doc, y, modules.map((m) => {
    const usable = m.applicable !== false && m.score != null;
    return [
      `${m.short || m.id} - ${m.name || ""}`,
      usable ? `${m.score} / 100 (grade ${m.grade})` : "Not needed for this site",
      `${m.passed || 0} passed, ${m.warnings || 0} need work, ${m.failed || 0} failed`,
    ];
  }), layout, ["Module", "Score", "Checks"]);

  const open = modules.flatMap((m) =>
    m.checks
      .filter((c) => c.status === "fail" || c.status === "warn")
      .map((c) => [`${m.short || m.id}: ${c.title}`, c.status === "fail" ? "Failed" : "Needs work", `${c.detail || ""}\nFix: ${c.fix || "-"}`])
  );
  if (!open.length) return;
  y = sectionTitle(doc, `Module checks to fix (${open.length})`, "", layout);
  kvTable(doc, y, open, layout, ["Check", "Result", "Found and how to fix"]);
}

function addKeywordSection(doc, pages, layout) {
  const words = buildKeywords(pages).slice(0, 15);
  if (!words.length) return;
  const y = sectionTitle(doc, "Words your site uses most", "Counted from the text of your pages. These are not Google rankings.", layout);
  kvTable(doc, y, words.map((w) => [w.keyword, `${w.uses} times`, `On ${w.pages} page${w.pages === 1 ? "" : "s"}`]), layout, ["Word", "Used", "Where"]);
}

function addExtendedSections(doc, report, layout) {
  const onPage = report.on_page_seo || {};
  const offPage = report.off_page_seo || {};
  const cwv = onPage.cwv || {};
  const m = cwv.metrics || {};

  // ---- Technology stack
  const tech = report.technologies || {};
  if (Array.isArray(tech.technologies)) {
    let ty = sectionTitle(doc, "Technology stack",
      tech.primary_platform
        ? `Main platform: ${tech.primary_platform}${tech.primary_platform_version ? " " + tech.primary_platform_version : ""}. Fixes: ${tech.autofix_message || ""}`
        : `No known platform detected. Fixes: ${tech.autofix_message || "manual"}`,
      layout);
    if (tech.technologies.length) {
      kvTable(doc, ty, tech.technologies.map((t) => [
        t.name + (t.version ? ` ${t.version}` : ""),
        (t.categories || []).join(", "),
        t.confidence < 100 ? `Likely - ${t.evidence}` : `Detected - ${t.evidence}`,
      ]), layout, ["Technology", "Category", "Evidence"]);
    }
  }

  // ---- Core Web Vitals / Page Speed
  let y = sectionTitle(doc, "Page Speed & Core Web Vitals (mobile)",
    `${cwv.available ? "Measured by Google PageSpeed Insights" : "Google speed test was not available for this audit"}`, layout);
  if (cwv.available && cwv.metrics) {
    kvTable(doc, y, [
      ["Performance score", fmt(m.performance_score, " / 100"), m.performance_score >= 90 ? "Good" : m.performance_score >= 50 ? "Needs improvement" : "Poor"],
      ["Largest Contentful Paint (LCP)", fmt(m.lcp_ms != null ? Math.round(m.lcp_ms) : null, " ms"), cwvRating(m.lcp_ms, 2500, 4000) + " (target <= 2500 ms)"],
      ["Cumulative Layout Shift (CLS)", fmt(m.cls), cwvRating(m.cls, 0.1, 0.25) + " (target <= 0.1)"],
      ["Interaction to Next Paint (INP)", fmt(m.inp_ms, " ms"), cwvRating(m.inp_ms, 200, 500) + " (target <= 200 ms)"],
      ["First Contentful Paint (FCP)", fmt(m.fcp_ms != null ? Math.round(m.fcp_ms) : null, " ms"), cwvRating(m.fcp_ms, 1800, 3000)],
      ["Total Blocking Time (TBT)", fmt(m.tbt_ms != null ? Math.round(m.tbt_ms) : null, " ms"), cwvRating(m.tbt_ms, 200, 600)],
      ["Server response (TTFB)", fmt(m.ttfb_ms != null ? Math.round(m.ttfb_ms) : null, " ms"), cwvRating(m.ttfb_ms, 800, 1800)],
    ], layout);
  } else {
    kvTable(doc, y, [
      ["Average TTFB (crawler)", fmt(onPage.avg_ttfb_ms, " ms"), "Measured by our crawler"],
      ["Median TTFB (crawler)", fmt(onPage.median_ttfb_ms, " ms"), "Measured by our crawler"],
      ["Core Web Vitals (LCP, CLS, INP)", "Not measured", NOT_CONNECTED],
    ], layout);
  }

  // ---- Off-Page SEO
  const bl = offPage.backlinks || {};
  const auth = offPage.authority || {};
  const social = offPage.social_and_brand || {};
  const profiles = social.profiles || [];
  y = sectionTitle(doc, "Off-Page SEO",
    offPage.score != null ? `Off-page score: ${offPage.score}/100 (${offPage.grade || ""})` : "No off-page score: it needs a backlink data source, and we do not guess it.", layout);
  kvTable(doc, y, [
    ["Off-page score", offPage.score != null ? `${offPage.score} / 100` : "Not scored", offPage.score != null ? `Grade: ${offPage.grade || "-"}` : NOT_CONNECTED],
    ["Total backlinks", fmt(bl.total_backlinks), bl.available ? `Connected (${bl.data_source || ""})` : NOT_CONNECTED],
    ["Referring domains", fmt(bl.referring_domains), bl.available ? "Connected" : NOT_CONNECTED],
    ["Domain authority / rank", fmt(auth.domain_authority ?? auth.open_page_rank ?? auth.dataforseo_rank), auth.data_source ? (String(auth.data_source).startsWith("Not") ? NOT_CONNECTED : `Connected (${auth.data_source})`) : NOT_CONNECTED],
    ["Spam score", fmt(bl.spam_score), bl.available ? "Connected" : NOT_CONNECTED],
    ["Social profiles linked", String(Array.isArray(profiles) ? profiles.length : 0), Array.isArray(profiles) && profiles.length ? "Yes - found on site" : "No - none linked from the site"],
    ["HTTPS", offPage.domain_signals?.is_https ? "Yes" : "No", offPage.domain_signals?.is_https ? "Good" : "Poor"],
  ], layout);

  const comps = offPage.competitor_comparison?.items || [];
  if (offPage.competitor_comparison?.available && comps.length > 0) {
    y = sectionTitle(doc, "Competitor comparison", "", layout);
    autoTable(doc, {
      startY: y,
      margin: { left: layout.margin, right: layout.margin, bottom: 44 },
      head: [["Domain", "Backlinks", "Referring domains", "Authority / rank"]],
      body: comps.map((c) => [toAscii(c.domain || ""), fmt(c.total_backlinks), fmt(c.referring_domains), fmt(c.domain_rank ?? c.open_page_rank)]),
      theme: "grid",
      headStyles: { fillColor: NAVY, textColor: [255, 255, 255], fontStyle: "bold", fontSize: 8.5 },
      bodyStyles: { fontSize: 8.5, textColor: [30, 41, 59] },
    });
  }

  // ---- Local SEO & Google Business Profile
  const local = offPage.local_citations || {};
  const gbp = local.google_business || {};
  const nap = local.nap || {};
  const reviews = local.reviews || {};
  y = sectionTitle(doc, "Local SEO & Google Business Profile",
    "Found on your website. Live Google rating and reviews need a Google connection.", layout);
  kvTable(doc, y, [
    ["Google Business / Maps link", gbp.has_gbp_link ? "Found" : "Not found", gbp.has_gbp_link ? `Yes - ${toAscii((gbp.gbp_links || [])[0] || "")}` : "No - link your Google Business Profile from the site"],
    ["Embedded Google Map", gbp.has_maps_embed ? "Found" : "Not found", gbp.has_maps_embed ? "Yes" : "No - embed your map on the contact page"],
    ["Click-to-call phone", (gbp.click_to_call_numbers || []).join(", ") || "Not found", (gbp.click_to_call_numbers || []).length ? "Yes" : "No"],
    ["LocalBusiness schema", local.has_local_business_schema ? "Present" : "Missing", local.has_local_business_schema ? "Yes" : "Missing - add LocalBusiness JSON-LD"],
    ["Business name (NAP)", fmt(nap.name), nap.name ? "Yes" : "Missing"],
    ["Address (NAP)", fmt(nap.address), nap.address ? "Yes" : "Missing"],
    ["Phone (NAP)", fmt(nap.telephone), nap.telephone ? "Yes" : "Missing"],
    ["Google rating & reviews", reviews.rating != null ? `${reviews.rating} stars (${reviews.review_count ?? 0} reviews)` : "N/A", reviews.available ? `Connected (${reviews.data_source})` : NOT_CONNECTED],
  ], layout);

  // ---- Data sources
  const ps = offPage.provider_status || {};
  y = sectionTitle(doc, "Data sources used in this report",
    "Numbers are never estimated. Sections marked 'Not connected' have no data source yet.", layout);
  kvTable(doc, y, [
    ["Website crawler & on-page checks", "Built-in", "Connected"],
    ["Google Analytics / Search Console", "Visitors from Google", report.organic_traffic != null ? "Connected" : NOT_CONNECTED],
    ["Google PageSpeed Insights", "Core Web Vitals", cwv.available ? "Connected" : NOT_CONNECTED],
    ["OpenPageRank", "Domain authority", ps.openpagerank ? "Connected" : NOT_CONNECTED],
    ["Google Places", "Google rating & reviews", ps.google_places ? "Connected" : NOT_CONNECTED],
    ["DataForSEO / Moz", "Backlinks & spam score", ps.dataforseo || ps.moz ? "Connected" : NOT_CONNECTED],
  ], layout, ["Data source", "Provides", "Status"]);
}

export function buildSeoReportPdf(report, extra = {}) {
  if (!report) {
    throw new Error("No SEO report data available to export.");
  }

  const doc = new jsPDF({ unit: "pt", format: "a4" });
  const pageWidth = doc.internal.pageSize.getWidth();
  const pageHeight = doc.internal.pageSize.getHeight();
  const margin = 40;

  const websiteUrl = toAscii(report.website_url || report.url || "Website");
  const score = Number(report.score ?? report.seo_score ?? 0);
  const grade = toAscii(report.grade || "Audited");
  const pagesScanned = report.pages_scanned ?? 0;
  const summary = report.summary || {};
  const crawlStats = report.crawl_stats || {};
  const catScores = report.category_scores || {};
  const issues = consolidateForPdf(report.issues || []);
  const extraPages = Array.isArray(extra.pages) ? extra.pages : [];
  const metrics = extra.metrics || buildMetrics(report, extraPages);

  const criticalCount =
    summary.critical ?? issues.filter((i) => i.severity === "Critical").length;
  const highCount =
    summary.high ?? issues.filter((i) => i.severity === "High").length;
  const mediumCount =
    summary.medium ?? issues.filter((i) => i.severity === "Medium").length;
  const lowCount =
    summary.low ?? issues.filter((i) => i.severity === "Low").length;

  const createdDate = toAscii(
    report.created_at
      ? new Date(report.created_at).toLocaleString()
      : new Date().toLocaleString()
  );

  // 1. Branded Dark Navy Header Banner
  doc.setFillColor(10, 22, 40);
  doc.rect(0, 0, pageWidth, 108, "F");

  doc.setFillColor(37, 99, 235);
  doc.rect(0, 104, pageWidth, 4, "F");

  doc.setTextColor(147, 197, 253);
  doc.setFont("helvetica", "bold");
  doc.setFontSize(10);
  doc.text("SEOPILOT  |  COMPLETE SEO AUDIT REPORT", margin, 34);

  doc.setTextColor(255, 255, 255);
  doc.setFontSize(20);
  doc.text("Website SEO Performance Report", margin, 60);

  doc.setFont("helvetica", "normal");
  doc.setFontSize(10);
  doc.setTextColor(203, 213, 225);
  doc.text(`Website: ${websiteUrl}`, margin, 82);
  doc.text(`Audited: ${createdDate}`, pageWidth - margin, 82, {
    align: "right",
  });

  // 2. Executive KPI Cards Row
  const kpiTop = 126;
  const gap = 12;
  const cardWidth = (pageWidth - margin * 2 - gap * 3) / 4;
  const cardHeight = 66;

  const scoreColor =
    score >= 85
      ? [5, 150, 105]
      : score >= 65
      ? [37, 99, 235]
      : score >= 45
      ? [217, 119, 6]
      : [220, 38, 38];

  const kpis = [
    {
      label: "OVERALL SEO SCORE",
      value: `${score} / 100`,
      sub: `Grade: ${grade}`,
      color: scoreColor,
    },
    {
      label: "PAGES CRAWLED",
      value: `${crawlStats.crawled_urls ?? pagesScanned}`,
      sub: `Discovered: ${crawlStats.discovered_urls ?? pagesScanned} | Failed: ${crawlStats.failed_urls ?? 0}`,
      color: [10, 22, 40],
    },
    {
      label: "CRITICAL / HIGH",
      value: String(criticalCount + highCount),
      sub: `${criticalCount} Critical | ${highCount} High`,
      color: criticalCount + highCount > 0 ? [220, 38, 38] : [5, 150, 105],
    },
    {
      label: "SERVER REPLY TIME",
      value: metrics.ttfbMs != null ? `${metrics.ttfbMs} ms` : "N/A",
      sub: metrics.organicTraffic != null ? `Google visitors: ${metrics.organicTraffic}` : "Google visitors: not connected",
      color: [10, 22, 40],
    },
  ];

  kpis.forEach((kpi, idx) => {
    const x = margin + idx * (cardWidth + gap);
    doc.setFillColor(246, 249, 254);
    doc.setDrawColor(225, 233, 245);
    doc.roundedRect(x, kpiTop, cardWidth, cardHeight, 6, 6, "FD");

    doc.setFont("helvetica", "bold");
    doc.setFontSize(7.5);
    doc.setTextColor(100, 116, 139);
    doc.text(kpi.label, x + 9, kpiTop + 17);

    doc.setFontSize(14);
    doc.setTextColor(...kpi.color);
    doc.text(kpi.value, x + 9, kpiTop + 38);

    doc.setFont("helvetica", "normal");
    doc.setFontSize(7.5);
    doc.setTextColor(71, 85, 105);
    doc.text(kpi.sub, x + 9, kpiTop + 54);
  });

  // 2B. Secondary Metrics Strip (SEO Issues, Missing Meta Descriptions, Broken Links, Links)
  const stripTop = kpiTop + cardHeight + 10;
  const stripMetrics = [
    ["SEO Issues", String(metrics.issues)],
    ["Missing Meta Desc", String(metrics.missingMeta)],
    ["Broken Links", String(metrics.brokenLinks)],
    ["Internal / External", `${summary.internal_links ?? "N/A"} / ${summary.external_links ?? "N/A"}`],
  ];
  const stripW = (pageWidth - margin * 2 - gap * 3) / 4;
  stripMetrics.forEach(([lbl, val], idx) => {
    const x = margin + idx * (stripW + gap);
    doc.setFillColor(255, 255, 255);
    doc.setDrawColor(225, 233, 245);
    doc.roundedRect(x, stripTop, stripW, 34, 5, 5, "FD");
    doc.setFont("helvetica", "bold");
    doc.setFontSize(7);
    doc.setTextColor(100, 116, 139);
    doc.text(lbl.toUpperCase(), x + 8, stripTop + 13);
    doc.setFontSize(10.5);
    doc.setTextColor(10, 22, 40);
    doc.text(val, x + 8, stripTop + 27);
  });

  // 3. Category Scores Grid (every saved category)
  let nextY = stripTop + 48;
  const cats = [
    ["On-Page", catScores.on_page],
    ["Content", catScores.content],
    ["Technical", catScores.technical],
    ["Image", catScores.image],
    ["Link", catScores.link],
    ["Advanced", catScores.advanced],
    ["Mobile", catScores.mobile],
    ["Performance", catScores.performance],
  ].filter(([, val]) => val !== undefined);

  if (cats.length > 0) {
    const pillGap = 6;
    const pillW = (pageWidth - margin * 2 - pillGap * (cats.length - 1)) / cats.length;
    cats.forEach(([label, val], idx) => {
      const x = margin + idx * (pillW + pillGap);
      doc.setFillColor(255, 255, 255);
      doc.setDrawColor(225, 233, 245);
      doc.roundedRect(x, nextY, pillW, 38, 4, 4, "FD");

      doc.setFont("helvetica", "bold");
      doc.setFontSize(7);
      doc.setTextColor(100, 116, 139);
      doc.text(label, x + pillW / 2, nextY + 14, { align: "center" });

      doc.setFontSize(10.5);
      doc.setTextColor(10, 22, 40);
      doc.text(`${val}/100`, x + pillW / 2, nextY + 30, { align: "center" });
    });

    nextY += 54;
  } else {
    nextY += 14;
  }

  // 4. Issues Table
  doc.setFont("helvetica", "bold");
  doc.setFontSize(13);
  doc.setTextColor(10, 22, 40);
  doc.text(`Detected SEO Issues (${metrics.issues})`, margin, nextY);

  if (issues.length === 0) {
    doc.setFillColor(236, 253, 245);
    doc.setDrawColor(187, 247, 208);
    doc.roundedRect(margin, nextY + 14, pageWidth - margin * 2, 48, 6, 6, "FD");
    doc.setFont("helvetica", "bold");
    doc.setFontSize(11);
    doc.setTextColor(5, 150, 105);
    doc.text(
      "Great work! No SEO issues were detected in this audit.",
      margin + 14,
      nextY + 42
    );
  } else {
    const rows = issues.map((iss) => {
      const pagesList =
        iss.affected_pages.length > 0
          ? iss.affected_pages.slice(0, 4).join("\n") +
            (iss.affected_pages.length > 4
              ? `\n(+${iss.affected_pages.length - 4} more pages)`
              : "")
          : websiteUrl;

      const fixCell = iss.current_value
        ? `${iss.suggested_fix}\nDetected: ${iss.current_value.slice(0, 110)}`
        : iss.suggested_fix;

      return [
        `${iss.title}\n[${iss.category}]`,
        iss.severity,
        iss.affected_pages.length > 1
          ? `${iss.affected_pages.length} pages:\n${pagesList}`
          : pagesList,
        fixCell,
      ];
    });

    autoTable(doc, {
      startY: nextY + 12,
      margin: { left: margin, right: margin, bottom: 44 },
      head: [["Issue & Category", "Severity", "Affected Page(s)", "Recommended Fix"]],
      body: rows,
      theme: "grid",
      headStyles: {
        fillColor: [10, 22, 40],
        textColor: [255, 255, 255],
        fontStyle: "bold",
        fontSize: 9,
        cellPadding: 8,
      },
      bodyStyles: {
        fontSize: 8.5,
        textColor: [30, 41, 59],
        cellPadding: 8,
        valign: "top",
        overflow: "linebreak",
      },
      alternateRowStyles: {
        fillColor: [248, 250, 254],
      },
      columnStyles: {
        0: { cellWidth: 118, fontStyle: "bold" },
        1: { cellWidth: 58, halign: "center", fontStyle: "bold" },
        2: { cellWidth: 145 },
        3: { cellWidth: "auto" },
      },
      didParseCell: (hookData) => {
        if (hookData.section === "body" && hookData.column.index === 1) {
          const val = String(hookData.cell.raw || "");
          if (val === "Critical") {
            hookData.cell.styles.textColor = [153, 27, 27];
            hookData.cell.styles.fillColor = [254, 226, 226];
          } else if (val === "High") {
            hookData.cell.styles.textColor = [220, 38, 38];
            hookData.cell.styles.fillColor = [254, 242, 242];
          } else if (val === "Medium") {
            hookData.cell.styles.textColor = [217, 119, 6];
            hookData.cell.styles.fillColor = [255, 251, 235];
          } else if (val === "Info") {
            hookData.cell.styles.textColor = [71, 85, 105];
            hookData.cell.styles.fillColor = [241, 245, 249];
          } else {
            hookData.cell.styles.textColor = [37, 99, 235];
            hookData.cell.styles.fillColor = [239, 246, 255];
          }
        }
      },
    });
  }

  // 4B. Page-Wise Errors & Speed Summary Table (when page analyses are passed)
  if (extraPages.length > 0) {
    const afterIssuesY = (doc.lastAutoTable?.finalY || nextY + 60) + 24;
    if (afterIssuesY > pageHeight - 130) {
      doc.addPage();
    }
    const pageTableTitleY = afterIssuesY > pageHeight - 130 ? 50 : afterIssuesY;
    doc.setFont("helvetica", "bold");
    doc.setFontSize(13);
    doc.setTextColor(10, 22, 40);
    doc.text(`Pages: Issues & Speed (${extraPages.length > 40 ? `40 of ${extraPages.length}` : extraPages.length} pages)`, margin, pageTableTitleY);

    const pageRows = [...extraPages]
      .sort((a, b) => (b.issue_count || 0) - (a.issue_count || 0))
      .slice(0, 40)
      .map((p) => [
        toAscii(p.url || ""),
        String(p.status_code ?? "Failed"),
        pageOpened(p) ? `${p.score ?? 0}/100` : "-",
        p.ttfb_ms != null ? `${p.ttfb_ms} ms` : "N/A",
        !pageOpened(p) ? "-" : (p.meta_description_length ?? 0) === 0 ? "Missing" : `${p.meta_description_length} chars`,
        String(p.issue_count ?? 0),
      ]);

    autoTable(doc, {
      startY: pageTableTitleY + 10,
      margin: { left: margin, right: margin, bottom: 44 },
      head: [["Page URL", "Status", "Score", "TTFB", "Meta Desc", "Issues"]],
      body: pageRows,
      theme: "grid",
      headStyles: {
        fillColor: [10, 22, 40],
        textColor: [255, 255, 255],
        fontStyle: "bold",
        fontSize: 8.5,
        cellPadding: 7,
      },
      bodyStyles: {
        fontSize: 8,
        textColor: [30, 41, 59],
        cellPadding: 6,
      },
      alternateRowStyles: {
        fillColor: [248, 250, 254],
      },
      columnStyles: {
        0: { cellWidth: 248 },
        1: { cellWidth: 46, halign: "center" },
        2: { cellWidth: 52, halign: "center" },
        3: { cellWidth: 55, halign: "center" },
        4: { cellWidth: 68, halign: "center" },
        5: { cellWidth: 46, halign: "center", fontStyle: "bold" },
      },
    });
  }

  addModuleSections(doc, report, { margin, pageWidth, pageHeight });
  addKeywordSection(doc, extraPages, { margin, pageWidth, pageHeight });

  // 4C. Core Web Vitals, Off-Page, Local SEO / Google Business, Data Sources
  addExtendedSections(doc, report, { margin, pageWidth, pageHeight });

  // 5. Footer with Page Numbers
  const totalPages = doc.internal.getNumberOfPages();
  for (let p = 1; p <= totalPages; p += 1) {
    doc.setPage(p);
    doc.setDrawColor(229, 236, 246);
    doc.line(margin, pageHeight - 32, pageWidth - margin, pageHeight - 32);

    doc.setFont("helvetica", "normal");
    doc.setFontSize(8.5);
    doc.setTextColor(100, 116, 139);
    doc.text(
      "Generated by SEOPilot - AI-Powered SEO Analysis & Automation Platform",
      margin,
      pageHeight - 18
    );
    doc.text(
      `Page ${p} of ${totalPages}`,
      pageWidth - margin,
      pageHeight - 18,
      { align: "right" }
    );
  }

  const dateStamp = new Date().toISOString().slice(0, 10);
  const fileName = `seopilot-report-${safeSlug(websiteUrl)}-${dateStamp}.pdf`;
  const pdfBlob = new Blob([doc.output("arraybuffer")], {
    type: "application/pdf",
  });

  return { pdfBlob, fileName };
}

export function downloadSeoReportPdf(report, extra = {}) {
  const { pdfBlob, fileName } = buildSeoReportPdf(report, extra);
  const blobUrl = URL.createObjectURL(pdfBlob);

  const link = document.createElement("a");
  link.href = blobUrl;
  link.download = fileName;
  link.style.display = "none";
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);

  window.setTimeout(() => {
    URL.revokeObjectURL(blobUrl);
  }, 60000);
}
