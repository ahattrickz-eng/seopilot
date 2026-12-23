import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowUpRight,
  BarChart3,
  CheckCircle2,
  Clock3,
  Coins,
  Globe,
  KeyRound,
  Plus,
  Search,
} from "lucide-react";
import { Link } from "react-router-dom";

import { useAuth } from "../hooks/useAuth";
import { getWebsites } from "../services/websiteService";
import { getHistory, getReportById } from "../services/seoService";
import Loading from "../components/Loading";
import StatCard from "../components/StatCard";
import EmptyState from "../components/EmptyState";

const SEVERITY_FILTERS = ["All", "Critical", "High", "Medium", "Low", "Info"];

export default function Dashboard() {
  const { subscription, credits } = useAuth();
  const [websites, setWebsites] = useState([]);
  const [history, setHistory] = useState([]);
  const [latestFullReport, setLatestFullReport] = useState(null);
  const [severityFilter, setSeverityFilter] = useState("All");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    (async () => {
      try {
        const [w, h] = await Promise.all([
          getWebsites(),
          getHistory({ sort_by: "created_at", sort_order: "desc", limit: 20 }).catch(
            () => ({ reports: [] })
          ),
        ]);
        const siteList = Array.isArray(w) ? w : w.websites || [];
        const reportList = Array.isArray(h) ? h : h.reports || [];
        setWebsites(siteList);
        setHistory(reportList);

        if (reportList.length > 0 && reportList[0].id) {
          const full = await getReportById(reportList[0].id).catch(() => null);
          if (full?.report) {
            setLatestFullReport(full.report);
          }
        }
      } catch (e) {
        setError(e.message);
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  const latestIssues = useMemo(
    () => (Array.isArray(latestFullReport?.issues) ? latestFullReport.issues : []),
    [latestFullReport]
  );

  const filteredIssues = useMemo(() => {
    if (severityFilter === "All") return latestIssues;
    return latestIssues.filter((i) => i.severity === severityFilter);
  }, [latestIssues, severityFilter]);

  const categoryScoreList = useMemo(() => {
    const cs =
      latestFullReport?.on_page_seo?.category_scores ||
      latestFullReport?.category_scores ||
      {};
    return [
      { label: "On-Page SEO", value: cs.on_page },
      { label: "Technical SEO", value: cs.technical },
      { label: "Image SEO", value: cs.image },
      { label: "Link SEO", value: cs.link },
      { label: "Advanced SEO", value: cs.advanced },
      { label: "Mobile SEO", value: cs.mobile },
      { label: "Performance SEO", value: cs.performance },
    ].filter((c) => typeof c.value === "number");
  }, [latestFullReport]);

  if (loading) return <Loading label="Loading your dashboard..." />;

  const avg = history.length
    ? Math.round(
        history.reduce((s, r) => s + (Number(r.score ?? r.seo_score) || 0), 0) /
          history.length
      )
    : 0;
  const totalCriticalHigh = history.length
    ? history[0].critical_issues ?? 0
    : 0;

  return (
    <div className="fade-in">
      <div className="page-heading">
        <div>
          <span className="eyebrow">OVERVIEW</span>
          <h2>Your SEO workspace</h2>
          <p>
            Monitor category scores, filter issues by severity, and track historical audit
            reports across your websites.
          </p>
        </div>
        <Link to="/websites" className="btn btn-primary">
          <Plus size={17} /> Add website
        </Link>
      </div>

      {error && (
        <div className="alert alert-warning">
          {error} — Check that your FastAPI backend is running.
        </div>
      )}

      {/* Subscription & AI Credits Banner */}
      <div className="fixes-notice mb-4">
        <div className="d-flex align-items-center flex-wrap gap-2">
          <Coins size={18} className="text-primary flex-shrink-0" />
          <span>
            Active Plan: <strong>{subscription?.plan_name || "Basic"}</strong> · Remaining AI Credits:{" "}
            <strong className="text-primary">{credits?.remaining ?? 0}</strong> (Used:{" "}
            {credits?.used ?? 0} / Issued: {credits?.initial ?? 0})
          </span>
        </div>
        <div className="d-flex flex-wrap gap-2">
          <Link to="/billing" className="btn btn-sm btn-primary">
            Manage Plan &amp; Credits
          </Link>
          <Link to="/api-keys" className="btn btn-sm btn-outline-secondary">
            <KeyRound size={14} /> WordPress API Keys
          </Link>
        </div>
      </div>

      {/* Workspace KPIs */}
      <div className="stats-grid">
        <StatCard
          label="Websites"
          value={websites.length}
          note="Connected to your workspace"
          icon={Globe}
        />
        <StatCard
          label="Audits completed"
          value={history.length}
          note="Stored historical reports"
          icon={Search}
          tone="purple"
        />
        <StatCard
          label="Average SEO score"
          value={history.length ? `${avg}/100` : "—"}
          note="Across historical reports"
          icon={CheckCircle2}
          tone="green"
        />
        <StatCard
          label="Latest critical/high"
          value={totalCriticalHigh}
          note="High-priority issues in latest audit"
          icon={AlertTriangle}
          tone="orange"
        />
      </div>

      {/* Category Scores Breakdown (Latest Audit) */}
      {categoryScoreList.length > 0 && (
        <section className="content-panel mt-4">
          <div className="panel-heading flex-wrap gap-2">
            <div>
              <h5>Latest audit category scores</h5>
              <p>
                Website: <strong>{latestFullReport.website_url}</strong> · Overall:{" "}
                <strong>{latestFullReport.score}/100</strong>
                {(latestFullReport.median_ttfb_ms ?? latestFullReport.summary?.median_ttfb_ms) !=
                  null &&
                  ` · Median TTFB: ${
                    latestFullReport.median_ttfb_ms ??
                    latestFullReport.summary?.median_ttfb_ms
                  } ms`}
              </p>
            </div>
            {latestFullReport.website_id && (
              <Link
                to={`/report/${latestFullReport.website_id}`}
                className="text-link"
              >
                Open full report <ArrowUpRight size={15} />
              </Link>
            )}
          </div>

          <div className="cat-scores-grid">
            {categoryScoreList.map((cat) => {
              const val = cat.value;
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
        </section>
      )}

      {/* Severity-Filtered Priority Issues from Latest Audit */}
      {latestIssues.length > 0 && (
        <section className="content-panel mt-4">
          <div className="panel-heading flex-wrap gap-2">
            <div>
              <h5>Latest detected issues</h5>
              <p>
                Showing {Math.min(8, filteredIssues.length)} of {filteredIssues.length}{" "}
                issue(s) matching filter
              </p>
            </div>
            {latestFullReport?.website_id && (
              <Link
                to={`/issues/${latestFullReport.website_id}`}
                className="text-link"
              >
                Inspect all issues <ArrowUpRight size={15} />
              </Link>
            )}
          </div>

          <div className="d-flex flex-wrap gap-2 mb-3">
            {SEVERITY_FILTERS.map((sev) => {
              const cnt =
                sev === "All"
                  ? latestIssues.length
                  : latestIssues.filter((i) => i.severity === sev).length;
              return (
                <button
                  key={sev}
                  type="button"
                  className={`btn btn-sm ${
                    severityFilter === sev ? "btn-primary" : "btn-outline-secondary"
                  }`}
                  onClick={() => setSeverityFilter(sev)}
                >
                  {sev} ({cnt})
                </button>
              );
            })}
          </div>

          {filteredIssues.length > 0 ? (
            <div className="table-responsive">
              <table className="table align-middle issue-table mb-0">
                <thead>
                  <tr>
                    <th>Issue &amp; Category</th>
                    <th>Severity</th>
                    <th>Pages / Occurrences</th>
                    <th>Recommended Fix</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredIssues.slice(0, 8).map((iss, idx) => (
                    <tr key={`${iss.title}-${idx}`}>
                      <td>
                        <strong className="text-dark d-block">{iss.title}</strong>
                        <small className="text-muted">{iss.category}</small>
                      </td>
                      <td>
                        <span
                          className={`badge rounded-pill ${
                            iss.severity === "Critical" || iss.severity === "High"
                              ? "text-bg-danger"
                              : iss.severity === "Medium"
                              ? "text-bg-warning"
                              : "text-bg-light border text-primary"
                          }`}
                        >
                          {iss.severity}
                        </span>
                      </td>
                      <td>
                        {iss.affected_pages_count ?? iss.affected_count ?? 1} page(s)
                        {iss.total_occurrences > (iss.affected_count ?? 1)
                          ? ` · ${iss.total_occurrences} occ.`
                          : ""}
                      </td>
                      <td>{iss.suggested_fix}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="empty-state py-3">
              No {severityFilter} issues in your latest report.
            </div>
          )}
        </section>
      )}

      {/* Historical Reports Table */}
      <section className="content-panel mt-4">
        <div className="panel-heading">
          <div>
            <h5>
              <Clock3 size={15} className="me-1 text-primary" />
              Historical SEO reports
            </h5>
            <p>Recent audits stored in MySQL (newest first)</p>
          </div>
          <Link to="/history" className="text-link">
            View full history <ArrowUpRight size={15} />
          </Link>
        </div>

        {history.length > 0 ? (
          <div className="table-responsive">
            <table className="table align-middle issue-table mb-0">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Website</th>
                  <th>Score</th>
                  <th>Pages</th>
                  <th>Errors</th>
                  <th>Critical</th>
                  <th>Median TTFB</th>
                  <th className="text-end">Open</th>
                </tr>
              </thead>
              <tbody>
                {history.slice(0, 6).map((r, i) => (
                  <tr key={r.id || i}>
                    <td style={{ whiteSpace: "nowrap" }}>
                      {r.created_at
                        ? new Date(r.created_at).toLocaleString()
                        : r.report_date || "—"}
                    </td>
                    <td className="fw-semibold">{r.website_url || "Website"}</td>
                    <td>
                      <span className="score-badge">{r.score ?? 0}</span>
                    </td>
                    <td>{r.total_pages_crawled ?? r.pages_scanned ?? 0}</td>
                    <td>{r.seo_errors ?? r.issue_count ?? 0}</td>
                    <td>{r.critical_issues ?? 0}</td>
                    <td>
                      {(r.median_ttfb_ms ?? r.avg_ttfb_ms) != null
                        ? `${r.median_ttfb_ms ?? r.avg_ttfb_ms} ms`
                        : "—"}
                    </td>
                    <td className="text-end" style={{ whiteSpace: "nowrap" }}>
                      {r.website_id && (
                        <div className="d-inline-flex gap-1">
                          <Link
                            className="btn btn-sm btn-outline-secondary"
                            to={`/report/${r.website_id}?reportId=${r.id}`}
                          >
                            <BarChart3 size={13} />
                            Report
                          </Link>
                          <Link
                            className="btn btn-sm btn-outline-primary"
                            to={`/analysis/${r.website_id}`}
                          >
                            Analyse
                          </Link>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState
            title="No historical reports yet"
            description="Run your first SEO analysis to begin tracking trends over time."
          />
        )}
      </section>

      {/* Connected Websites */}
      <section className="content-panel mt-4">
        <div className="panel-heading">
          <div>
            <h5>Your websites</h5>
            <p>Manage your websites and open their latest analysis or report.</p>
          </div>
          <Link to="/websites" className="text-link">
            View all <ArrowUpRight size={15} />
          </Link>
        </div>

        {websites.length ? (
          <div className="website-list">
            {websites.slice(0, 5).map((w, i) => {
              const wid = w._id || w.id;
              return (
                <div className="website-row" key={wid || i}>
                  <div className="site-icon">
                    <Globe size={19} />
                  </div>
                  <div className="site-info">
                    <strong>{w.name || w.url}</strong>
                    <small>{w.url}</small>
                  </div>
                  <span className="status-pill">{w.status || "Added"}</span>
                  <Link className="btn btn-sm btn-outline-primary" to={`/analysis/${wid}`}>
                    Analyse
                  </Link>
                  <Link className="btn btn-sm btn-outline-secondary" to={`/report/${wid}`}>
                    <BarChart3 size={14} />
                    Report
                  </Link>
                </div>
              );
            })}
          </div>
        ) : (
          <EmptyState
            title="No websites added"
            description="Add your first website to begin crawling and SEO analysis."
          />
        )}
      </section>
    </div>
  );
}
