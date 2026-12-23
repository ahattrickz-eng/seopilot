function escapeCsv(value) {
  const str = String(value ?? "").replace(/\r?\n/g, " ");
  if (/[",]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

function safeSlug(url) {
  try {
    const host = new URL(url).hostname.replace(/^www\./, "");
    return host.replace(/[^a-z0-9]+/gi, "-").replace(/^-+|-+$/g, "").toLowerCase() || "website";
  } catch {
    return "website";
  }
}

function triggerCsvDownload(csvContent, fileName) {
  const blob = new Blob(["\uFEFF" + csvContent], {
    type: "text/csv;charset=utf-8;",
  });
  const blobUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = blobUrl;
  link.download = fileName;
  link.style.display = "none";
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  window.setTimeout(() => URL.revokeObjectURL(blobUrl), 60000);
}

export function downloadSeoIssuesCsv(report) {
  if (!report) {
    throw new Error("No SEO report available to export.");
  }

  const issues = Array.isArray(report.issues) ? report.issues : [];
  const websiteUrl = report.website_url || report.url || "website";

  const headers = [
    "Issue Name",
    "SEO Category",
    "Scope",
    "Severity",
    "Affected Pages Count",
    "Affected Page URLs",
    "Actual Detected Value",
    "Explanation",
    "Recommended Fix",
  ];

  const rows = issues.map((iss) => {
    const pages = Array.isArray(iss.affected_pages)
      ? iss.affected_pages
      : iss.page_url
      ? [iss.page_url]
      : [];

    return [
      iss.title || "SEO issue",
      iss.category || "Technical SEO",
      iss.scope === "website" ? "Website-level" : "Page-level",
      iss.severity || "Low",
      iss.affected_count ?? pages.length ?? 1,
      pages.join(" | "),
      iss.current_value || "",
      iss.explanation || iss.description || "",
      iss.suggested_fix || "",
    ].map(escapeCsv);
  });

  const csv = [headers.map(escapeCsv).join(","), ...rows.map((r) => r.join(","))].join("\n");
  const dateStamp = new Date().toISOString().slice(0, 10);
  triggerCsvDownload(csv, `seopilot-issues-${safeSlug(websiteUrl)}-${dateStamp}.csv`);
}

export function downloadSeoPagesCsv(websiteUrl, pages) {
  if (!Array.isArray(pages) || pages.length === 0) {
    throw new Error("No page-wise analysis data available to export.");
  }

  const headers = [
    "Page URL",
    "HTTP Status",
    "Page SEO Score",
    "Title",
    "Title Length",
    "Meta Description Length",
    "Canonical URL",
    "H1 Count",
    "H2 Count",
    "Word Count",
    "Internal Links",
    "External Links",
    "Images",
    "Missing Alt Images",
    "Issues Count",
  ];

  const rows = pages.map((p) =>
    [
      p.url || "",
      p.status_code ?? "Failed",
      p.score ?? 0,
      p.title || "",
      p.title_length ?? 0,
      p.meta_description_length ?? 0,
      p.canonical || "",
      p.h1_count ?? 0,
      p.h2_count ?? 0,
      p.word_count ?? 0,
      p.internal_links_count ?? 0,
      p.external_links_count ?? 0,
      p.images_count ?? 0,
      p.missing_alt_count ?? 0,
      p.issue_count ?? 0,
    ].map(escapeCsv)
  );

  const csv = [headers.map(escapeCsv).join(","), ...rows.map((r) => r.join(","))].join("\n");
  const dateStamp = new Date().toISOString().slice(0, 10);
  triggerCsvDownload(csv, `seopilot-pages-${safeSlug(websiteUrl)}-${dateStamp}.csv`);
}
