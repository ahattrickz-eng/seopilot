import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  ArrowLeft,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Search,
  ShieldCheck,
  Sparkles,
} from "lucide-react";

import { getSeoIssues, getSeoPages } from "../services/seoService";
import Loading from "../components/Loading";

function normalizeUrlForMatch(url) {
  return String(url || "").trim().replace(/\/+$/, "").toLowerCase();
}

function getSeverityBadgeClass(severity) {
  const s = String(severity || "Low").toLowerCase();
  if (s === "critical") return "text-bg-danger";
  if (s === "high") return "text-bg-danger bg-opacity-75";
  if (s === "medium" || s === "warning") return "text-bg-warning";
  if (s === "info") return "text-bg-secondary";
  return "text-bg-primary";
}

function getGroupLabel(severity) {
  const s = String(severity || "Low").toLowerCase();
  if (s === "critical" || s === "high") return "Critical Error";
  if (s === "medium" || s === "warning") return "Warning";
  return "Recommendation";
}

export default function PageAnalysis() {
  const { websiteId } = useParams();

  const [issues, setIssues] = useState([]);
  const [pages, setPages] = useState([]);
  const [pagesMeta, setPagesMeta] = useState({ total: 0, page: 1, total_pages: 1 });

  const [pageSearch, setPageSearch] = useState("");
  const [pageStatusFilter, setPageStatusFilter] = useState("all");
  const [expandedRows, setExpandedRows] = useState({});
  const [expandedIssueKeys, setExpandedIssueKeys] = useState({});

  const [loading, setLoading] = useState(true);
  const [loadingPages, setLoadingPages] = useState(false);
  const [error, setError] = useState("");

  const loadPages = useCallback(
    async (pageNum = 1, searchStr = pageSearch, statusVal = pageStatusFilter) => {
      setLoadingPages(true);
      try {
        const data = await getSeoPages(websiteId, {
          page: pageNum,
          limit: 15,
          search: searchStr || undefined,
          status_filter: statusVal !== "all" ? statusVal : undefined,
        });
        setPages(data?.pages || []);
        setPagesMeta({
          total: data?.total || 0,
          page: data?.page || 1,
          total_pages: data?.total_pages || 1,
        });
      } catch (err) {
        setError(err.message || "Unable to load page-wise SEO data.");
        setPages([]);
      } finally {
        setLoadingPages(false);
      }
    },
    [websiteId, pageSearch, pageStatusFilter]
  );

  useEffect(() => {
    setLoading(true);
    setError("");

    Promise.all([
      getSeoIssues(websiteId, { limit: 500 }).catch(() => null),
      getSeoPages(websiteId, { page: 1, limit: 15 }),
    ])
      .then(([issuesData, pagesData]) => {
        const issueList = Array.isArray(issuesData)
          ? issuesData
          : issuesData?.issues || [];
        setIssues(issueList);

        setPages(pagesData?.pages || []);
        setPagesMeta({
          total: pagesData?.total || 0,
          page: pagesData?.page || 1,
          total_pages: pagesData?.total_pages || 1,
        });
      })
      .catch((err) => {
        setError(err.message || "Unable to load page-wise SEO issues.");
      })
      .finally(() => {
        setLoading(false);
      });
  }, [websiteId]);

  // Fallback map from consolidated report issues when an older page doc lacks rich per-page issues
  const issuesByPageUrl = useMemo(() => {
    const map = new Map();
    issues.forEach((issue) => {
      if (!issue || typeof issue !== "object") return;
      const urls = new Set();
      if (Array.isArray(issue.affected_pages)) {
        issue.affected_pages.forEach((u) => {
          if (typeof u === "string" && u.trim()) urls.add(normalizeUrlForMatch(u));
        });
      }
      if (typeof issue.page_url === "string" && issue.page_url.trim()) {
        urls.add(normalizeUrlForMatch(issue.page_url));
      }
      urls.forEach((key) => {
        if (!map.has(key)) map.set(key, []);
        map.get(key).push(issue);
      });
    });
    return map;
  }, [issues]);

  const toggleRow = (key) => {
    setExpandedRows((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const toggleIssueDetail = (key) => {
    setExpandedIssueKeys((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  if (loading) {
    return <Loading label="Loading page-wise SEO issues..." />;
  }

  return (
    <div className="fade-in">
      <div className="page-heading">
        <div>
          <span className="eyebrow">PAGE-BY-PAGE AUDIT</span>
          <h2>Page-wise SEO issues</h2>
          <p>
            Expand any crawled page to inspect individual issues with problematic HTML,
            detected vs expected values, confidence levels, and AI fixes.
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

      <section className="content-panel">
        <div className="panel-heading flex-wrap gap-3">
          <div>
            <h5>Analyzed pages</h5>
            <p>{pagesMeta.total} analyzed page(s) stored for this report</p>
          </div>

          <div className="d-flex flex-wrap align-items-center gap-2">
            <div className="input-group input-group-sm" style={{ width: 240 }}>
              <span className="input-group-text bg-white">
                <Search size={13} />
              </span>
              <input
                type="text"
                className="form-control"
                placeholder="Search page URL or title..."
                value={pageSearch}
                onChange={(e) => {
                  const v = e.target.value;
                  setPageSearch(v);
                  loadPages(1, v, pageStatusFilter);
                }}
              />
            </div>

            <select
              className="form-select form-select-sm"
              style={{ width: "auto" }}
              value={pageStatusFilter}
              onChange={(e) => {
                const v = e.target.value;
                setPageStatusFilter(v);
                loadPages(1, pageSearch, v);
              }}
            >
              <option value="all">All statuses</option>
              <option value="healthy">Healthy (2xx/3xx)</option>
              <option value="errors">Errors (4xx/5xx/Failed)</option>
            </select>
          </div>
        </div>

        {loadingPages ? (
          <Loading label="Loading pages..." />
        ) : pages.length > 0 ? (
          <>
            <div className="table-responsive">
              <table className="table align-middle issue-table mb-0">
                <thead>
                  <tr>
                    <th>Page URL</th>
                    <th>Status</th>
                    <th>Score</th>
                    <th>Median TTFB</th>
                    <th>Title (chars)</th>
                    <th>Meta Desc</th>
                    <th>H1</th>
                    <th>Words</th>
                    <th>Issues / Occ.</th>
                    <th className="text-end">Details</th>
                  </tr>
                </thead>
                <tbody>
                  {pages.map((p, idx) => {
                    const rowKey = p.id || `${p.url}-${idx}`;
                    const isOpen = Boolean(expandedRows[rowKey]);
                    const st = p.status_code;
                    const stClass =
                      st && st < 400 ? "text-bg-success" : "text-bg-danger";

                    // Prefer rich per-page issues stored in db.report_pages; fallback to consolidated map
                    const richStored =
                      Array.isArray(p.issues) && p.issues.some((x) => x.problematic_html || x.suggested_fix)
                        ? p.issues
                        : null;
                    const pageIssues =
                      richStored || issuesByPageUrl.get(normalizeUrlForMatch(p.url)) || [];
                    const issueCount = p.issue_count ?? pageIssues.length;
                    const occCount =
                      p.occurrence_count ??
                      pageIssues.reduce((sum, it) => sum + (it.occurrence_count || 1), 0);

                    return (
                      <Fragment key={rowKey}>
                        <tr>
                          <td className="url-cell" style={{ maxWidth: 270 }}>
                            <a
                              href={p.url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="fw-semibold text-break d-inline-flex align-items-center gap-1"
                            >
                              <span>{p.url}</span>
                              <ExternalLink size={11} />
                            </a>
                            {p.title && (
                              <div
                                className="text-muted small text-truncate"
                                style={{ maxWidth: 260 }}
                              >
                                {p.title}
                              </div>
                            )}
                          </td>
                          <td>
                            <span className={`badge ${stClass}`}>
                              {st ?? "Failed"}
                            </span>
                          </td>
                          <td>
                            <span className="score-badge">{p.score ?? 0}</span>
                          </td>
                          <td>
                            {p.ttfb_ms != null ? `${p.ttfb_ms} ms` : "—"}
                            {Array.isArray(p.ttfb_samples_ms) && p.ttfb_samples_ms.length > 1 && (
                              <small className="d-block text-muted" style={{ fontSize: 10 }}>
                                median of {p.ttfb_samples_ms.length}
                              </small>
                            )}
                          </td>
                          <td>{p.title_length ?? 0}</td>
                          <td>{p.meta_description_length ?? 0}</td>
                          <td>{p.h1_count ?? 0}</td>
                          <td>{p.word_count ?? 0}</td>
                          <td>
                            <span className="badge text-bg-light border text-dark">
                              {issueCount}
                            </span>
                            {occCount > issueCount && (
                              <small className="d-block text-muted" style={{ fontSize: 10 }}>
                                {occCount} occ.
                              </small>
                            )}
                          </td>
                          <td className="text-end">
                            <button
                              type="button"
                              className="btn btn-sm btn-outline-secondary py-1 px-2"
                              onClick={() => toggleRow(rowKey)}
                            >
                              {isOpen ? (
                                <>
                                  Hide <ChevronUp size={13} />
                                </>
                              ) : (
                                <>
                                  Inspect <ChevronDown size={13} />
                                </>
                              )}
                            </button>
                          </td>
                        </tr>

                        {isOpen && (
                          <tr>
                            <td colSpan={10} className="bg-light p-3">
                              <div className="d-flex align-items-center justify-content-between flex-wrap gap-2 mb-3">
                                <div className="fw-bold small text-dark">
                                  Detected issues on {p.url} ({pageIssues.length} unique ·{" "}
                                  {occCount} occurrence{occCount === 1 ? "" : "s"})
                                </div>
                                <Link
                                  to={`/ai-solver/${websiteId}?pageUrl=${encodeURIComponent(p.url)}`}
                                  className="btn btn-sm btn-primary py-1 px-2"
                                >
                                  <Sparkles size={13} />
                                  Fix this page with AI
                                </Link>
                              </div>

                              {pageIssues.length > 0 ? (
                                <div className="d-grid gap-2">
                                  {pageIssues.map((iss, iIdx) => {
                                    const issKey = `${rowKey}-iss-${iIdx}`;
                                    const issOpen = Boolean(expandedIssueKeys[issKey]);
                                    return (
                                      <div
                                        key={issKey}
                                        className="bg-white border rounded p-3"
                                      >
                                        <div
                                          className="d-flex align-items-center justify-content-between flex-wrap gap-2"
                                          style={{ cursor: "pointer" }}
                                          onClick={() => toggleIssueDetail(issKey)}
                                        >
                                          <div className="d-flex align-items-center gap-2 flex-wrap">
                                            <span
                                              className={`badge ${getSeverityBadgeClass(
                                                iss.severity
                                              )}`}
                                            >
                                              {iss.severity || "Low"}
                                            </span>
                                            <strong className="text-dark">
                                              {iss.title}
                                            </strong>
                                            <span className="badge text-bg-light border text-muted">
                                              {iss.category || "Technical SEO"}
                                            </span>
                                            <span className="badge text-bg-light border text-secondary">
                                              {getGroupLabel(iss.severity)}
                                            </span>
                                            {iss.confidence && (
                                              <span className="badge text-bg-light border text-success d-inline-flex align-items-center gap-1">
                                                <ShieldCheck size={10} />
                                                {iss.confidence}
                                              </span>
                                            )}
                                          </div>
                                          <button
                                            type="button"
                                            className="btn btn-sm btn-link text-decoration-none p-0 small"
                                          >
                                            {issOpen ? (
                                              <>
                                                Less <ChevronUp size={13} />
                                              </>
                                            ) : (
                                              <>
                                                Details <ChevronDown size={13} />
                                              </>
                                            )}
                                          </button>
                                        </div>

                                        {issOpen && (
                                          <div className="mt-3 pt-2 border-top d-grid gap-2 small">
                                            {(iss.explanation || iss.description) && (
                                              <div>
                                                <strong className="text-muted text-uppercase d-block" style={{ fontSize: 10 }}>
                                                  Explanation
                                                </strong>
                                                <p className="mb-0 text-dark">
                                                  {iss.explanation || iss.description}
                                                </p>
                                              </div>
                                            )}

                                            <div className="row g-2">
                                              {iss.current_value && (
                                                <div className="col-md-6">
                                                  <strong className="text-muted text-uppercase d-block" style={{ fontSize: 10 }}>
                                                    Detected Value
                                                  </strong>
                                                  <code className="d-block p-2 rounded bg-light border text-dark text-break">
                                                    {iss.current_value}
                                                  </code>
                                                </div>
                                              )}
                                              {iss.expected_value && (
                                                <div className="col-md-6">
                                                  <strong className="text-muted text-uppercase d-block" style={{ fontSize: 10 }}>
                                                    Expected Value
                                                  </strong>
                                                  <code
                                                    className="d-block p-2 rounded border text-break"
                                                    style={{
                                                      background: "#f3fcf7",
                                                      borderColor: "#c3e6cb",
                                                      color: "#15803d",
                                                    }}
                                                  >
                                                    {iss.expected_value}
                                                  </code>
                                                </div>
                                              )}
                                            </div>

                                            {iss.problematic_html && (
                                              <div>
                                                <strong className="text-muted text-uppercase d-block" style={{ fontSize: 10 }}>
                                                  Problematic HTML
                                                </strong>
                                                <pre
                                                  className="mb-0 p-2 rounded border"
                                                  style={{
                                                    background: "#fff9f8",
                                                    borderColor: "#f8d7da",
                                                    color: "#991b1b",
                                                    whiteSpace: "pre-wrap",
                                                    wordBreak: "break-word",
                                                  }}
                                                >
                                                  {iss.problematic_html}
                                                </pre>
                                              </div>
                                            )}

                                            {iss.suggested_fix && (
                                              <div className="text-success">
                                                <strong>Recommended fix:</strong>{" "}
                                                {iss.suggested_fix}
                                              </div>
                                            )}
                                          </div>
                                        )}
                                      </div>
                                    );
                                  })}
                                </div>
                              ) : (
                                <div className="small text-muted">
                                  No page-specific issues recorded for this URL.
                                </div>
                              )}
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {pagesMeta.total_pages > 1 && (
              <div className="d-flex align-items-center justify-content-between pt-3 mt-2 border-top">
                <small className="text-muted">
                  Page {pagesMeta.page} of {pagesMeta.total_pages} ({pagesMeta.total} total)
                </small>
                <div className="d-flex gap-2">
                  <button
                    type="button"
                    className="btn btn-sm btn-outline-secondary"
                    disabled={pagesMeta.page <= 1}
                    onClick={() =>
                      loadPages(pagesMeta.page - 1, pageSearch, pageStatusFilter)
                    }
                  >
                    Previous
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm btn-outline-secondary"
                    disabled={pagesMeta.page >= pagesMeta.total_pages}
                    onClick={() =>
                      loadPages(pagesMeta.page + 1, pageSearch, pageStatusFilter)
                    }
                  >
                    Next
                  </button>
                </div>
              </div>
            )}
          </>
        ) : (
          <div className="empty-state">
            Run a new SEO analysis to populate detailed page-wise issues.
          </div>
        )}
      </section>
    </div>
  );
}
