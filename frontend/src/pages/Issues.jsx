import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { ArrowLeft, Globe, Layers, Search } from "lucide-react";

import {
  getSeoIssues,
  getSeoReport,
  refreshOffPageReport,
} from "../services/seoService";
import IssueTable from "../components/IssueTable";
import OffPageSeoTab from "../components/OffPageSeoTab";
import Loading from "../components/Loading";

const SEVERITY_LEVELS = ["All", "Critical", "High", "Medium", "Low", "Info"];
const SEVERITY_RANK = { critical: 0, high: 1, medium: 2, warning: 2, low: 3, info: 4 };

function normalizeSeverity(severity) {
  const val = String(severity || "Low").trim().toLowerCase();
  if (val === "critical") return "Critical";
  if (val === "high") return "High";
  if (val === "medium" || val === "warning") return "Medium";
  if (val === "info") return "Info";
  return "Low";
}

function groupSeoIssues(issues) {
  if (!Array.isArray(issues)) return [];

  const groups = new Map();

  issues.forEach((raw) => {
    if (!raw || typeof raw !== "object") return;

    const title = String(raw.title || raw.issue || raw.name || "SEO issue");
    const severity = normalizeSeverity(raw.severity || raw.priority);
    const category = String(raw.category || "Technical SEO");
    const scope = raw.scope === "website" ? "website" : "page";
    const pillar =
      raw.pillar === "off_page" || category === "Off-Page SEO"
        ? "off_page"
        : "on_page";
    const key = `${title}|${category}|${scope}|${pillar}|${severity}`;

    const incomingPages = [];
    if (Array.isArray(raw.affected_pages)) {
      raw.affected_pages.forEach((p) => {
        if (typeof p === "string" && p.trim()) incomingPages.push(p.trim());
      });
    }
    if (typeof raw.page_url === "string" && raw.page_url.trim()) {
      incomingPages.push(raw.page_url.trim());
    }

    const incomingLinks = Array.isArray(raw.affected_links)
      ? raw.affected_links
      : [];

    if (!groups.has(key)) {
      const uniquePages = Array.from(new Set(incomingPages));
      const seenLinks = new Set();
      const uniqueLinks = [];

      incomingLinks.forEach((link) => {
        const lKey =
          typeof link === "string"
            ? link
            : `${link?.url || ""}|${link?.type || ""}`;
        if (lKey && !seenLinks.has(lKey)) {
          seenLinks.add(lKey);
          uniqueLinks.push(link);
        }
      });

      groups.set(key, {
        ...raw,
        title,
        category,
        scope,
        pillar,
        severity,
        affected_pages: uniquePages,
        affected_count: uniquePages.length || raw.affected_count || 1,
        affected_links: uniqueLinks.slice(0, 15),
        _seenLinks: seenLinks,
      });
    } else {
      const existing = groups.get(key);

      incomingPages.forEach((p) => {
        if (!existing.affected_pages.includes(p)) {
          existing.affected_pages.push(p);
        }
      });
      existing.affected_count = existing.affected_pages.length || 1;

      incomingLinks.forEach((link) => {
        const lKey =
          typeof link === "string"
            ? link
            : `${link?.url || ""}|${link?.type || ""}`;
        if (
          lKey &&
          !existing._seenLinks.has(lKey) &&
          existing.affected_links.length < 15
        ) {
          existing._seenLinks.add(lKey);
          existing.affected_links.push(link);
        }
      });
    }
  });

  return Array.from(groups.values())
    .map(({ _seenLinks, ...clean }) => clean)
    .sort((a, b) => {
      const rankDiff =
        (SEVERITY_RANK[a.severity.toLowerCase()] ?? 5) -
        (SEVERITY_RANK[b.severity.toLowerCase()] ?? 5);
      if (rankDiff !== 0) return rankDiff;
      return (b.affected_pages?.length || 1) - (a.affected_pages?.length || 1);
    });
}

export default function Issues() {
  const { websiteId } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();

  const initialTab = searchParams.get("tab") === "off_page" ? "off_page" : "on_page";
  const initialSev = searchParams.get("severity");
  const validInitialSev = SEVERITY_LEVELS.includes(initialSev) ? initialSev : "All";
  const initialScope = searchParams.get("scope");
  const validInitialScope = ["website", "page"].includes(initialScope) ? initialScope : "all";

  const [activeTab, setActiveTab] = useState(initialTab);
  const [issues, setIssues] = useState([]);
  const [report, setReport] = useState(null);
  const [groupFilter, setGroupFilter] = useState("all");
  const [severityFilter, setSeverityFilter] = useState(validInitialSev);
  const [confidenceFilter, setConfidenceFilter] = useState("All");
  const [categoryFilter, setCategoryFilter] = useState("All");
  const [scopeFilter, setScopeFilter] = useState(validInitialScope);
  const [searchQuery, setSearchQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [refreshingOffPage, setRefreshingOffPage] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    setLoading(true);
    setError("");

    Promise.all([
      getSeoIssues(websiteId, { limit: 500 }),
      getSeoReport(websiteId).catch(() => null),
    ])
      .then(([issuesData, reportData]) => {
        const originalIssues = Array.isArray(issuesData)
          ? issuesData
          : issuesData?.issues || [];

        setIssues(groupSeoIssues(originalIssues));
        if (reportData?.report) {
          setReport(reportData.report);
        }
      })
      .catch((err) => {
        setError(err.message || "Unable to load SEO issues.");
      })
      .finally(() => {
        setLoading(false);
      });
  }, [websiteId]);

  const handleTabChange = (nextTab) => {
    setActiveTab(nextTab);
    const nextParams = new URLSearchParams(searchParams);
    nextParams.set("tab", nextTab);
    setSearchParams(nextParams, { replace: true });
  };

  const handleRefreshOffPage = async (competitors = []) => {
    setRefreshingOffPage(true);
    setError("");
    try {
      const data = await refreshOffPageReport(websiteId, competitors);
      if (data?.off_page_seo) {
        setReport((prev) =>
          prev
            ? { ...prev, off_page_seo: data.off_page_seo }
            : { website_id: websiteId, off_page_seo: data.off_page_seo }
        );
      }
    } catch (err) {
      setError(err.message || "Unable to refresh Off-Page SEO data.");
    } finally {
      setRefreshingOffPage(false);
    }
  };

  const onPageIssues = useMemo(
    () =>
      issues.filter(
        (i) => i.pillar !== "off_page" && i.category !== "Off-Page SEO"
      ),
    [issues]
  );

  const offPage = report?.off_page_seo || null;
  const offPageIssueCount =
    offPage?.issues?.length ??
    issues.filter((i) => i.pillar === "off_page" || i.category === "Off-Page SEO").length;

  const categories = useMemo(() => {
    const set = new Set(onPageIssues.map((i) => i.category).filter(Boolean));
    return ["All", ...Array.from(set).sort()];
  }, [onPageIssues]);

  const counts = useMemo(() => {
    return {
      All: onPageIssues.length,
      Critical: onPageIssues.filter((i) => i.severity === "Critical").length,
      High: onPageIssues.filter((i) => i.severity === "High").length,
      Medium: onPageIssues.filter((i) => i.severity === "Medium").length,
      Low: onPageIssues.filter((i) => i.severity === "Low").length,
      Info: onPageIssues.filter((i) => i.severity === "Info").length,
    };
  }, [onPageIssues]);

  const groupCounts = useMemo(() => {
    const getGroup = (i) =>
      i.issue_group ||
      (i.severity === "Critical" || i.severity === "High"
        ? "critical_error"
        : i.severity === "Medium"
        ? "warning"
        : "recommendation");
    return {
      all: onPageIssues.length,
      critical_error: onPageIssues.filter((i) => getGroup(i) === "critical_error").length,
      warning: onPageIssues.filter((i) => getGroup(i) === "warning").length,
      recommendation: onPageIssues.filter((i) => getGroup(i) === "recommendation").length,
    };
  }, [onPageIssues]);

  const visibleOnPageIssues = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return onPageIssues.filter((i) => {
      const grp =
        i.issue_group ||
        (i.severity === "Critical" || i.severity === "High"
          ? "critical_error"
          : i.severity === "Medium"
          ? "warning"
          : "recommendation");
      if (groupFilter !== "all" && grp !== groupFilter) return false;
      if (severityFilter !== "All" && i.severity !== severityFilter) return false;
      if (
        confidenceFilter !== "All" &&
        String(i.confidence || "Medium").toLowerCase() !== confidenceFilter.toLowerCase()
      ) {
        return false;
      }
      if (categoryFilter !== "All" && i.category !== categoryFilter) return false;
      if (scopeFilter !== "all" && (i.scope || "page") !== scopeFilter) return false;
      if (q) {
        const hay = [
          i.title,
          i.category,
          i.explanation,
          i.description,
          i.current_value,
          i.problematic_html,
          i.expected_value,
          i.suggested_fix,
          ...(i.affected_pages || []),
        ]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [onPageIssues, groupFilter, severityFilter, confidenceFilter, categoryFilter, scopeFilter, searchQuery]);

  if (loading) {
    return <Loading label="Loading SEO issues..." />;
  }

  const categoryScores =
    report?.on_page_seo?.category_scores || report?.category_scores || {};
  const cwv = report?.on_page_seo?.cwv || null;
  const summary = report?.summary || {};

  const catList = [
    { label: "On-Page & Content SEO", value: categoryScores.on_page },
    { label: "Technical SEO", value: categoryScores.technical },
    { label: "Image SEO", value: categoryScores.image },
    { label: "Link SEO", value: categoryScores.link },
    { label: "Structured Data & Social", value: categoryScores.advanced },
    { label: "Mobile SEO", value: categoryScores.mobile },
    { label: "Performance & CWV", value: categoryScores.performance },
  ].filter((c) => c.value !== undefined);

  return (
    <div className="fade-in">
      <div className="page-heading">
        <div>
          <span className="eyebrow">AUDIT FINDINGS</span>
          <h2>SEO issues</h2>
          <p>
            Complete On-Page SEO and Off-Page SEO analysis grouped across your website.
          </p>
        </div>

        <div className="d-flex flex-wrap align-items-center gap-2">
          <Link
            to={`/analysis/${websiteId}`}
            className="btn btn-sm btn-outline-secondary px-3 py-2"
          >
            <ArrowLeft size={14} />
            Back to analysis
          </Link>
        </div>
      </div>

      {error && <div className="alert alert-warning">{error}</div>}

      {/* On-Page SEO & Off-Page SEO Tabs inside View SEO Issues */}
      <div className="solver-tabs mb-4" role="tablist" aria-label="SEO issue pillar tabs">
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "on_page"}
          className={`solver-tab ${activeTab === "on_page" ? "active" : ""}`}
          onClick={() => handleTabChange("on_page")}
        >
          <Layers size={15} />
          On-Page SEO
          <span className="badge text-bg-light text-dark ms-1">
            {onPageIssues.length}
          </span>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "off_page"}
          className={`solver-tab ${activeTab === "off_page" ? "active" : ""}`}
          onClick={() => handleTabChange("off_page")}
        >
          <Globe size={15} />
          Off-Page SEO
          <span className="badge text-bg-light text-dark ms-1">
            {offPageIssueCount}
          </span>
        </button>
      </div>

      {/* TAB 1: ON-PAGE SEO (Category Scores Box directly on top of Issues Table) */}
      {activeTab === "on_page" && (
        <div className="d-grid gap-4">
          {catList.length > 0 && (
            <section className="content-panel">
              <div className="panel-heading flex-wrap gap-2">
                <div>
                  <h5>On-Page SEO category scores</h5>
                  <p>
                    Overall On-Page Score:{" "}
                    <strong>{report?.on_page_seo?.score ?? report?.score ?? 0}/100</strong>
                    {(summary.median_ttfb_ms ?? summary.avg_ttfb_ms) != null
                      ? ` · Median TTFB: ${summary.median_ttfb_ms ?? summary.avg_ttfb_ms} ms`
                      : ""}
                  </p>
                </div>
                <div className="d-flex gap-2">
                  <button
                    type="button"
                    className={`badge border p-2 ${
                      scopeFilter === "website"
                        ? "text-bg-primary border-primary"
                        : "text-bg-light text-dark"
                    }`}
                    onClick={() =>
                      setScopeFilter((prev) => (prev === "website" ? "all" : "website"))
                    }
                  >
                    Website-level: {onPageIssues.filter((i) => i.scope === "website").length}
                  </button>
                  <button
                    type="button"
                    className={`badge border p-2 ${
                      scopeFilter === "page"
                        ? "text-bg-primary border-primary"
                        : "text-bg-light text-dark"
                    }`}
                    onClick={() =>
                      setScopeFilter((prev) => (prev === "page" ? "all" : "page"))
                    }
                  >
                    Page-level: {onPageIssues.filter((i) => i.scope !== "website").length}
                  </button>
                </div>
              </div>

              <div className="cat-scores-grid">
                {catList.map((cat) => {
                  const val = Number(cat.value ?? 0);
                  const tone =
                    val >= 85
                      ? "#16a34a"
                      : val >= 65
                      ? "#5856e8"
                      : val >= 45
                      ? "#d97706"
                      : "#dc2626";
                  return (
                    <div className="cat-score-box" key={cat.label}>
                      <div className="d-flex justify-content-between align-items-baseline mb-2">
                        <span>{cat.label}</span>
                        <strong style={{ color: tone }}>{val}/100</strong>
                      </div>
                      <div className="progress" style={{ height: 7 }}>
                        <div
                          className="progress-bar"
                          style={{ width: `${val}%`, backgroundColor: tone }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>

              {cwv && (
                <div className="mt-3 pt-3 border-top small text-muted">
                  <strong>Core Web Vitals (FCP / LCP / CLS / INP): </strong>
                  {cwv.available && cwv.metrics ? (
                    <span>
                      FCP: <strong>{cwv.metrics.fcp_ms ?? "—"} ms</strong> · LCP:{" "}
                      <strong>{cwv.metrics.lcp_ms ?? "—"} ms</strong> · CLS:{" "}
                      <strong>{cwv.metrics.cls ?? "—"}</strong> · INP:{" "}
                      <strong>{cwv.metrics.inp_ms ?? "N/A"} ms</strong> ({cwv.data_source})
                    </span>
                  ) : (
                    <span>
                      Unavailable — {cwv.data_source}. Showing live measured HTTP TTFB
                      and static CWV HTML indicators.
                    </span>
                  )}
                </div>
              )}
            </section>
          )}

          <section className="content-panel">
            <div className="panel-heading flex-wrap gap-3">
              <div>
                <h5>On-Page SEO issues</h5>
                <p>
                  Showing {visibleOnPageIssues.length} of {onPageIssues.length} unique issue(s)
                  — click any row for explanation, detected value &amp; affected URLs
                </p>
              </div>

              <div className="d-flex flex-wrap align-items-center gap-2">
                <div className="input-group input-group-sm" style={{ width: 240 }}>
                  <span className="input-group-text bg-white">
                    <Search size={13} />
                  </span>
                  <input
                    type="text"
                    className="form-control"
                    placeholder="Search issue or URL..."
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                  />
                </div>

                <select
                  className="form-select form-select-sm"
                  style={{ width: "auto" }}
                  value={scopeFilter}
                  onChange={(e) => setScopeFilter(e.target.value)}
                >
                  <option value="all">All scopes</option>
                  <option value="website">Website-level</option>
                  <option value="page">Page-level</option>
                </select>

                <select
                  className="form-select form-select-sm"
                  style={{ width: "auto" }}
                  value={confidenceFilter}
                  onChange={(e) => setConfidenceFilter(e.target.value)}
                >
                  <option value="All">All confidence</option>
                  <option value="High">High confidence</option>
                  <option value="Medium">Medium confidence</option>
                  <option value="Low">Low confidence</option>
                </select>

                <select
                  className="form-select form-select-sm"
                  style={{ width: "auto" }}
                  value={categoryFilter}
                  onChange={(e) => setCategoryFilter(e.target.value)}
                >
                  {categories.map((cat) => (
                    <option key={cat} value={cat}>
                      {cat === "All" ? "All categories" : cat}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {/* Separate Critical Errors, Warnings & Informational Recommendations */}
            <div className="d-flex flex-wrap gap-2 mb-2 pb-2 border-bottom">
              {[
                ["all", `All Groups (${groupCounts.all})`, "btn-dark"],
                ["critical_error", `Critical Errors (${groupCounts.critical_error})`, "btn-danger"],
                ["warning", `Warnings (${groupCounts.warning})`, "btn-warning"],
                ["recommendation", `Recommendations (${groupCounts.recommendation})`, "btn-info text-white"],
              ].map(([val, lbl, activeCls]) => (
                <button
                  key={val}
                  type="button"
                  className={`btn btn-sm ${
                    groupFilter === val ? activeCls : "btn-outline-secondary"
                  }`}
                  onClick={() => setGroupFilter(val)}
                >
                  {lbl}
                </button>
              ))}
            </div>

            <div className="d-flex flex-wrap gap-2 mb-3">
              {SEVERITY_LEVELS.map((level) => (
                <button
                  key={level}
                  type="button"
                  className={`btn btn-sm ${
                    severityFilter === level ? "btn-primary" : "btn-outline-secondary"
                  }`}
                  onClick={() => setSeverityFilter(level)}
                >
                  {level} ({counts[level] ?? 0})
                </button>
              ))}
            </div>

            <IssueTable issues={visibleOnPageIssues} />
          </section>
        </div>
      )}

      {/* TAB 2: OFF-PAGE SEO */}
      {activeTab === "off_page" && (
        <OffPageSeoTab
          offPage={offPage}
          refreshing={refreshingOffPage}
          onRefresh={handleRefreshOffPage}
        />
      )}
    </div>
  );
}
