import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  BarChart3,
  Calendar,
  Download,
  RotateCcw,
} from "lucide-react";

import { getAllSeoPages, getHistory, getReportById } from "../services/seoService";
import { getWebsites } from "../services/websiteService";
import { downloadSeoReportPdf } from "../utils/pdfReportGenerator";
import { findModule, scoreTone } from "../utils/optimizationModules";
import Loading from "../components/Loading";
import EmptyState from "../components/EmptyState";

export default function History() {
  const [searchParams, setSearchParams] = useSearchParams();
  const websiteId = searchParams.get("website") || "";
  const [sites, setSites] = useState([]);
  const [items, setItems] = useState([]);
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [sortBy, setSortBy] = useState("created_at");
  const [sortOrder, setSortOrder] = useState("desc");

  const [loading, setLoading] = useState(true);
  const [downloadingId, setDownloadingId] = useState("");
  const [error, setError] = useState("");

  // Websites for the filter; the history still works if this fails
  useEffect(() => {
    getWebsites()
      .then((d) => setSites(d.websites || []))
      .catch(() => {});
  }, []);

  useEffect(() => {
    let active = true; // a slower, older request must not replace newer results
    setLoading(true);
    setError("");
    getHistory({
      website_id: websiteId || undefined,
      start_date: startDate || undefined,
      end_date: endDate || undefined,
      tz_offset: new Date().getTimezoneOffset(),
      sort_by: sortBy,
      sort_order: sortOrder,
      limit: 500,
    })
      .then((d) => active && setItems(d.reports || []))
      .catch((e) => {
        if (!active) return;
        setItems([]);
        setError(e.message || "Unable to load your reports.");
      })
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [websiteId, startDate, endDate, sortBy, sortOrder]);

  const chooseWebsite = (id) => setSearchParams(id ? { website: id } : {}, { replace: true });

  const handleSort = (column) => {
    if (sortBy === column) {
      setSortOrder((prev) => (prev === "desc" ? "asc" : "desc"));
    } else {
      setSortBy(column);
      setSortOrder("desc");
    }
  };

  const renderSortIcon = (column) => {
    if (sortBy !== column) {
      return <ArrowUpDown size={11} className="ms-1 opacity-50" />;
    }
    return sortOrder === "asc" ? (
      <ArrowUp size={11} className="ms-1 text-primary" />
    ) : (
      <ArrowDown size={11} className="ms-1 text-primary" />
    );
  };

  const handleDownload = async (reportItem) => {
    const reportId = reportItem.id || reportItem._id;
    if (!reportId) return;

    setDownloadingId(reportId);
    setError("");
    try {
      const data = await getReportById(reportId);
      const { pages } = await getAllSeoPages(reportItem.website_id, reportId).catch(() => ({ pages: [] }));
      downloadSeoReportPdf(data.report || reportItem, { pages });
    } catch (err) {
      setError(err.message || "Unable to download PDF report.");
    } finally {
      setDownloadingId("");
    }
  };

  const hasFilters = Boolean(startDate || endDate || websiteId);
  const currentSite = sites.find((s) => s.id === websiteId);

  return (
    <div className="fade-in">
      <div className="page-heading">
        <div>
          <span className="eyebrow">SAVED REPORTS</span>
          <h2>Analysis history</h2>
          <p>
            Every finished audit of your websites. Filter by website or date, sort any
            column, and open or download a report.
          </p>
        </div>
        <Link to="/websites" className="btn btn-sm btn-outline-primary">
          My websites
        </Link>
      </div>

      {error && <div className="alert alert-warning">{error}</div>}

      <section className="content-panel">
        <div className="panel-heading flex-wrap gap-3">
          <div>
            <h5>{currentSite ? currentSite.name || currentSite.url : "All websites"}</h5>
            <p>{loading ? "Loading..." : `${items.length} report(s)`}</p>
          </div>

          <div className="d-flex flex-wrap align-items-center gap-2">
            <select
              className="form-select form-select-sm"
              style={{ width: "auto", maxWidth: 240 }}
              aria-label="Filter by website"
              value={websiteId}
              onChange={(e) => chooseWebsite(e.target.value)}
            >
              <option value="">All websites</option>
              {websiteId && !currentSite && <option value={websiteId}>Selected website</option>}
              {sites.map((s) => (
                <option key={s.id} value={s.id}>{s.name || s.url}</option>
              ))}
            </select>

            <div className="input-group input-group-sm" style={{ width: "auto" }}>
              <span className="input-group-text bg-white">
                <Calendar size={13} className="me-1" /> From
              </span>
              <input
                type="date"
                className="form-control"
                aria-label="From date"
                max={endDate || undefined}
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
              />
            </div>

            <div className="input-group input-group-sm" style={{ width: "auto" }}>
              <span className="input-group-text bg-white">To</span>
              <input
                type="date"
                className="form-control"
                aria-label="To date"
                min={startDate || undefined}
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
              />
            </div>

            <select
              className="form-select form-select-sm"
              style={{ width: "auto" }}
              aria-label="Sort reports"
              value={`${sortBy}:${sortOrder}`}
              onChange={(e) => {
                const [col, ord] = e.target.value.split(":");
                setSortBy(col);
                setSortOrder(ord);
              }}
            >
              <option value="created_at:desc">Date: Newest First</option>
              <option value="created_at:asc">Date: Oldest First</option>
              <option value="score:desc">Score: Highest First</option>
              <option value="score:asc">Score: Lowest First</option>
              <option value="module_score:desc">Module Score: Highest First</option>
              <option value="module_score:asc">Module Score: Lowest First</option>
              <option value="seo_errors:desc">SEO Errors: Most First</option>
              <option value="critical_issues:desc">Critical Issues: Most First</option>
              <option value="total_pages_crawled:desc">Pages Crawled: Most First</option>
              <option value="avg_ttfb_ms:asc">Page Speed: Fastest TTFB</option>
            </select>

            {hasFilters && (
              <button
                type="button"
                className="btn btn-sm btn-outline-secondary"
                onClick={() => {
                  setStartDate("");
                  setEndDate("");
                  chooseWebsite("");
                }}
              >
                <RotateCcw size={13} />
                Reset
              </button>
            )}
          </div>
        </div>

        {loading ? (
          <Loading label="Loading reports..." />
        ) : items.length ? (
          <div className="table-responsive">
            <table className="table align-middle issue-table mb-0">
              <thead>
                <tr>
                  <th
                    style={{ cursor: "pointer" }}
                    onClick={() => handleSort("created_at")}
                  >
                    Date {renderSortIcon("created_at")}
                  </th>
                  <th>Website</th>
                  <th
                    style={{ cursor: "pointer" }}
                    onClick={() => handleSort("score")}
                  >
                    SEO score {renderSortIcon("score")}
                  </th>
                  <th
                    style={{ cursor: "pointer" }}
                    onClick={() => handleSort("module_score")}
                  >
                    Modules {renderSortIcon("module_score")}
                  </th>
                  <th
                    style={{ cursor: "pointer" }}
                    onClick={() => handleSort("total_pages_crawled")}
                  >
                    Pages {renderSortIcon("total_pages_crawled")}
                  </th>
                  <th
                    style={{ cursor: "pointer" }}
                    onClick={() => handleSort("seo_errors")}
                  >
                    SEO Errors {renderSortIcon("seo_errors")}
                  </th>
                  <th
                    style={{ cursor: "pointer" }}
                    onClick={() => handleSort("critical_issues")}
                  >
                    Critical {renderSortIcon("critical_issues")}
                  </th>
                  <th
                    style={{ cursor: "pointer" }}
                    onClick={() => handleSort("missing_meta_descriptions")}
                  >
                    Missing Meta {renderSortIcon("missing_meta_descriptions")}
                  </th>
                  <th
                    style={{ cursor: "pointer" }}
                    onClick={() => handleSort("broken_links")}
                  >
                    Broken Links {renderSortIcon("broken_links")}
                  </th>
                  <th
                    style={{ cursor: "pointer" }}
                    onClick={() => handleSort("avg_ttfb_ms")}
                  >
                    Page Speed {renderSortIcon("avg_ttfb_ms")}
                  </th>
                  <th className="text-end">Actions</th>
                </tr>
              </thead>
              <tbody>
                {items.map((r, i) => {
                  const id = r._id || r.id;
                  const siteId = r.website_id || r.websiteId;
                  const isDownloading = downloadingId === id;
                  const formattedDate =
                    r.created_at || r.analyzed_at
                      ? new Date(r.created_at || r.analyzed_at).toLocaleString()
                      : r.report_date || "—";

                  return (
                    <tr key={id || i}>
                      <td style={{ whiteSpace: "nowrap" }}>{formattedDate}</td>
                      <td className="fw-semibold" style={{ maxWidth: 200 }}>
                        <span className="text-break">{r.website_name || r.website_url || "Website"}</span>
                        {r.website_name && r.website_name !== r.website_url && (
                          <small className="text-muted text-break d-block fw-normal">{r.website_url}</small>
                        )}
                      </td>
                      <td>
                        <span className="score-badge">
                          {r.score ?? r.seo_score ?? "—"}
                        </span>
                      </td>
                      <td title={(r.modules || []).map((m) => findModule(m)?.short || m).join(", ")}>
                        <strong style={{ color: scoreTone(r.module_score) }}>{r.module_score ?? "—"}</strong>
                        {r.modules?.length > 0 && (
                          <small className="text-muted d-block">{r.modules.length} checked</small>
                        )}
                      </td>
                      <td>{r.total_pages_crawled ?? r.pages_scanned ?? 0}</td>
                      <td>{r.seo_errors ?? r.issue_count ?? 0}</td>
                      <td>
                        <span
                          className={`badge ${
                            (r.critical_issues ?? 0) > 0
                              ? "text-bg-danger"
                              : "text-bg-success"
                          }`}
                        >
                          {r.critical_issues ?? 0}
                        </span>
                      </td>
                      <td>{r.missing_meta_descriptions ?? 0}</td>
                      <td>{r.broken_links ?? 0}</td>
                      <td style={{ whiteSpace: "nowrap" }}>
                        {r.avg_ttfb_ms != null ? `${r.avg_ttfb_ms} ms` : "—"}
                      </td>
                      <td className="text-end" style={{ whiteSpace: "nowrap" }}>
                        <div className="d-inline-flex align-items-center gap-1">
                          {siteId && (
                            <Link
                              className="btn btn-sm btn-outline-secondary"
                              to={`/report/${siteId}${id ? `?reportId=${id}` : ""}`}
                            >
                              <BarChart3 size={13} />
                              Report
                            </Link>
                          )}
                          {id && (
                            <button
                              type="button"
                              className="btn btn-sm btn-outline-primary"
                              disabled={isDownloading}
                              onClick={() => handleDownload(r)}
                            >
                              <Download size={13} />
                              {isDownloading ? "..." : "PDF"}
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState
            title={hasFilters ? "No reports match your filters" : "No reports yet"}
            description={
              hasFilters
                ? "Choose another website or date range, or reset the filters."
                : "Open My websites and run an audit. Its report will appear here."
            }
          />
        )}
      </section>
    </div>
  );
}
