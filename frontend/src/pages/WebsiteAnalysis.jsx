import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  Download,
  FileText,
  FileWarning,
  Globe,
  Play,
  RefreshCw,
  Sparkles,
  Square,
  Wrench,
} from "lucide-react";

import {
  getAllSeoPages,
  getCrawlStatus,
  getModuleCatalog,
  getSeoReport,
  startCrawl,
  stopCrawl,
} from "../services/seoService";
import { downloadSeoReportPdf } from "../utils/pdfReportGenerator";

import ModulePicker from "../components/ModulePicker";
import {
  OPTIMIZATION_MODULES,
  loadSavedModules,
  saveModules,
  scoreTone,
} from "../utils/optimizationModules";
import ScoreCard from "../components/ScoreCard";
import StatCard from "../components/StatCard";
import Loading from "../components/Loading";

const MAX_PAGE_OPTIONS = [
  { label: "All pages (Unlimited)", value: 0 },
  { label: "Up to 25 pages", value: 25 },
  { label: "Up to 50 pages", value: 50 },
  { label: "Up to 100 pages", value: 100 },
  { label: "Up to 250 pages", value: 250 },
];

const ACTIVE_STATUSES = new Set(["queued", "running", "analyzing", "stopping"]);

export default function WebsiteAnalysis() {
  const { websiteId } = useParams();

  const [report, setReport] = useState(null);
  const [crawlProgress, setCrawlProgress] = useState(null);
  const [maxPages, setMaxPages] = useState(0);
  const [modules, setModules] = useState(loadSavedModules);
  const [moduleAccess, setModuleAccess] = useState({});

  const changeModules = (ids) => {
    setModules(ids);
    saveModules(ids);
  };

  // Which modules this customer's plan allows (set by the super admin)
  useEffect(() => {
    getModuleCatalog()
      .then(({ modules: catalog = [] }) => {
        const map = Object.fromEntries(catalog.map((m) => [m.id, m]));
        setModuleAccess(map);
        setModules((cur) => {
          const allowed = catalog.filter((m) => m.allowed).map((m) => m.id);
          const kept = cur.filter((id) => allowed.includes(id));
          return kept.length ? kept : allowed;
        });
      })
      .catch(() => {});
  }, []);

  const [loading, setLoading] = useState(true);
  const [starting, setStarting] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const pollRef = useRef(null);

  const loadReport = useCallback(async () => {
    setError("");
    try {
      const [repData, statusData] = await Promise.all([
        getSeoReport(websiteId),
        getCrawlStatus(websiteId).catch(() => null),
      ]);
      setReport(repData.report || null);
      if (statusData && ACTIVE_STATUSES.has(statusData.status)) {
        setCrawlProgress(statusData);
      } else {
        setCrawlProgress(null);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [websiteId]);

  useEffect(() => {
    setLoading(true);
    loadReport();
  }, [loadReport]);

  // Poll crawl progress while a background crawl is active
  const isCrawling = Boolean(
    crawlProgress && ACTIVE_STATUSES.has(crawlProgress.status)
  );

  useEffect(() => {
    if (!isCrawling) {
      if (pollRef.current) {
        clearInterval(pollRef.current);
        pollRef.current = null;
      }
      return;
    }

    pollRef.current = setInterval(async () => {
      try {
        const statusData = await getCrawlStatus(websiteId);
        setCrawlProgress(statusData);

        if (!ACTIVE_STATUSES.has(statusData.status)) {
          clearInterval(pollRef.current);
          pollRef.current = null;
          setStopping(false);

          if (statusData.status === "failed") {
            setError(statusData.error || "Website crawl failed.");
          } else {
            const repData = await getSeoReport(websiteId);
            setReport(repData.report || null);
            setMessage(
              statusData.status === "stopped"
                ? "Crawl stopped."
                : "Analysis completed."
            );
          }
        }
      } catch (err) {
        setError(err.message);
      }
    }, 1200);

    return () => {
      if (pollRef.current) {
        clearInterval(pollRef.current);
        pollRef.current = null;
      }
    };
  }, [isCrawling, websiteId]);

  const handleStartCrawl = async () => {
    setStarting(true);
    setError("");
    setMessage("");

    try {
      const data = await startCrawl(websiteId, {
        max_pages: maxPages,
        async_mode: true,
        modules,
      });

      if (data.progress) {
        setCrawlProgress(data.progress);
      } else if (data.report) {
        setReport(data.report);
        setMessage("Analysis completed.");
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setStarting(false);
    }
  };

  const handleStopCrawl = async () => {
    setStopping(true);
    try {
      const res = await stopCrawl(websiteId);
      setMessage(res?.message || "Stopping crawl...");
    } catch (err) {
      setError(err.message);
      setStopping(false);
    }
  };

  const refreshReport = async () => {
    setLoading(true);
    setMessage("");
    await loadReport();
  };

  const handleDownloadPdf = async () => {
    if (!report) return;
    try {
      const { pages } = await getAllSeoPages(websiteId, report.id).catch(() => ({ pages: [] }));
      downloadSeoReportPdf(report, { pages });
    } catch (err) {
      setError(err.message || "Unable to generate PDF report.");
    }
  };

  if (loading) {
    return <Loading label="Loading SEO report..." />;
  }

  const score = report?.on_page_seo?.score ?? report?.score ?? 0;
  const grade = report?.on_page_seo?.grade || report?.grade || "Awaiting analysis";
  const allIssues = Array.isArray(report?.issues) ? report.issues : [];
  const summary = report?.summary || {};
  const crawlStats = report?.crawl_stats || {};
  const categoryScores =
    report?.on_page_seo?.category_scores || report?.category_scores || {};
  const offPage = report?.off_page_seo || null;
  const moduleResults = report?.optimization_modules?.results || null;

  const totalIssues = summary.total_issues ?? allIssues.length;
  const sevCounts = {
    Critical: summary.critical ?? allIssues.filter((i) => i.severity === "Critical").length,
    High: summary.high ?? allIssues.filter((i) => i.severity === "High").length,
    Medium: summary.medium ?? allIssues.filter((i) => i.severity === "Medium").length,
    Low: summary.low ?? allIssues.filter((i) => i.severity === "Low").length,
    Info: summary.info ?? allIssues.filter((i) => i.severity === "Info").length,
  };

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
      {/* Page Heading & Controls */}
      <div className="page-heading">
        <div>
          <span className="eyebrow">SEO AUDIT</span>
          <h2>Website analysis</h2>
          <p>{report?.website_url || `Website ID: ${websiteId}`}</p>
        </div>

        <div className="d-flex flex-wrap align-items-center gap-2">
          <select
            className="form-select form-select-sm"
            style={{ width: "auto", minWidth: 165 }}
            aria-label="Crawl page limit"
            value={maxPages}
            disabled={isCrawling || starting}
            onChange={(e) => setMaxPages(Number(e.target.value))}
          >
            {MAX_PAGE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>

          <button
            className="btn btn-sm btn-outline-secondary px-3 py-2"
            onClick={refreshReport}
            disabled={loading || isCrawling || starting}
          >
            <RefreshCw size={14} />
            Refresh
          </button>

          {report && (
            <button
              className="btn btn-sm btn-outline-primary px-3 py-2"
              onClick={handleDownloadPdf}
              disabled={isCrawling}
            >
              <Download size={14} />
              PDF
            </button>
          )}

          {isCrawling ? (
            <button
              className="btn btn-sm btn-danger px-3 py-2"
              disabled={stopping}
              onClick={handleStopCrawl}
            >
              <Square size={13} />
              {stopping ? "Stopping..." : "Stop Crawl"}
            </button>
          ) : (
            <button
              className="btn btn-sm btn-primary px-3 py-2"
              disabled={starting}
              onClick={handleStartCrawl}
            >
              <Play size={14} />
              {starting ? "Starting..." : `Start analysis (${modules.length} module${modules.length === 1 ? "" : "s"})`}
            </button>
          )}
        </div>
      </div>

      <ModulePicker value={modules} onChange={changeModules} disabled={isCrawling || starting} access={moduleAccess} />

      {/* Live Crawl Progress Panel */}
      {isCrawling && crawlProgress && (
        <section className="crawl-progress-card mb-4">
          <div className="d-flex align-items-center justify-content-between flex-wrap gap-2 mb-2">
            <div className="d-flex align-items-center gap-2">
              <div className="spinner-border spinner-border-sm text-primary" role="status" />
              <strong>
                {crawlProgress.status === "analyzing"
                  ? "Analyzing On-Page & Off-Page SEO checks..."
                  : crawlProgress.status === "stopping"
                  ? "Stopping crawl & saving report..."
                  : "Crawling website pages..."}
              </strong>
            </div>
            <span className="badge text-bg-primary">
              {crawlProgress.progress_percent ?? 0}% complete
            </span>
          </div>

          <div className="progress mb-3" style={{ height: 10, borderRadius: 999 }}>
            <div
              className="progress-bar progress-bar-striped progress-bar-animated bg-primary"
              style={{ width: `${Math.max(4, crawlProgress.progress_percent ?? 0)}%` }}
            />
          </div>

          <div className="crawl-progress-grid">
            <div>
              <span>Discovered</span>
              <strong>{crawlProgress.discovered_urls ?? 0}</strong>
            </div>
            <div>
              <span>Crawled</span>
              <strong className="text-success">{crawlProgress.crawled_urls ?? 0}</strong>
            </div>
            <div>
              <span>Pending</span>
              <strong className="text-primary">{crawlProgress.pending_urls ?? 0}</strong>
            </div>
            <div>
              <span>Failed</span>
              <strong className="text-danger">{crawlProgress.failed_urls ?? 0}</strong>
            </div>
          </div>

          {crawlProgress.current_url && (
            <small className="d-block text-muted mt-2 text-truncate">
              Current: {crawlProgress.current_url}
            </small>
          )}
        </section>
      )}

      {/* Alerts */}
      {error && <div className="alert alert-warning">{error}</div>}
      {message && <div className="alert alert-info">{message}</div>}

      {/* Overall Score & Audit Details */}
      <div className="analysis-top">
        <ScoreCard score={score} grade={grade} />

        <div className="analysis-details">
          <h5>Audit details</h5>
          <p>
            <span>Website URL</span>
            <strong>{report?.website_url || "Not available"}</strong>
          </p>
          <p>
            <span>Pages discovered / crawled / failed</span>
            <strong>
              {crawlStats.discovered_urls ?? report?.pages_scanned ?? 0} /{" "}
              {crawlStats.crawled_urls ?? report?.pages_scanned ?? 0} /{" "}
              {crawlStats.failed_urls ?? 0}
            </strong>
          </p>
          <p>
            <span>Average TTFB / Grade</span>
            <strong>
              {summary.avg_ttfb_ms != null ? `${summary.avg_ttfb_ms} ms` : "—"} · {grade}
            </strong>
          </p>
          <p>
            <span>Last analysed</span>
            <strong>
              {report?.created_at
                ? new Date(report.created_at).toLocaleString()
                : "Not available"}
            </strong>
          </p>
        </div>
      </div>

      {/* Optimization module scores from the latest audit */}
      {moduleResults && Object.keys(moduleResults).length > 0 && (
        <section className="content-panel mt-4">
          <div className="panel-heading flex-wrap gap-2">
            <div>
              <h5>Optimization modules</h5>
              <p>
                {Object.keys(moduleResults).length} module(s) audited
                {report?.optimization_modules?.overall_score != null &&
                  ` · overall ${report.optimization_modules.overall_score}/100`}
                . Open a module to see failing checks and fixes.
              </p>
            </div>
            <Link to={`/modules/${websiteId}`} className="text-link">All modules →</Link>
          </div>
          <div className="module-grid compact">
            {OPTIMIZATION_MODULES.filter((m) => moduleResults[m.id]).map((m) => {
              const r = moduleResults[m.id];
              const Icon = m.icon;
              return (
                <Link key={m.id} to={`/modules/${websiteId}/${m.id}`} className="module-card">
                  <div className="module-card-top">
                    <span className="module-card-icon"><Icon size={16} /></span>
                    <span className="module-card-score" style={{ color: scoreTone(r.score) }}>
                      {r.score != null ? r.score : "N/A"}
                    </span>
                  </div>
                  <strong>{m.short}</strong>
                  <small className="module-card-counts">{r.failed} failed · {r.warnings} warn</small>
                </Link>
              );
            })}
          </div>
        </section>
      )}

      {/* Severity-Based Issue Cards */}
      <div className="severity-cards-grid mt-4">
        {[
          ["Critical", sevCounts.Critical, "critical"],
          ["High", sevCounts.High, "high"],
          ["Medium", sevCounts.Medium, "medium"],
          ["Low", sevCounts.Low, "low"],
          ["Info", sevCounts.Info, "info"],
        ].map(([label, count, cls]) => (
          <Link
            key={label}
            to={`/issues/${websiteId}?severity=${label}`}
            className={`severity-summary-card ${cls}`}
          >
            <span>{label}</span>
            <strong>{count}</strong>
            <small>issue(s)</small>
          </Link>
        ))}
      </div>

      {/* Core Stats */}
      <div className="stats-grid mt-4">
        <StatCard label="Total SEO issues" value={totalIssues} icon={FileWarning} tone="orange" />
        <StatCard label="Pages crawled" value={report?.pages_scanned ?? 0} icon={Play} tone="purple" />
        <StatCard label="Internal links" value={summary.internal_links ?? "—"} icon={Play} tone="green" />
        <StatCard label="External links" value={summary.external_links ?? "—"} icon={Globe} />
      </div>

      {/* Quick Navigation (4 buttons in exact requested order) */}
      <div className="quick-links mt-4">
        <Link to={`/issues/${websiteId}`}>
          <FileWarning />
          View SEO issues
        </Link>

        <Link to={`/pages/${websiteId}`}>
          <FileText />
          Page-wise SEO issues
        </Link>

        <Link to={`/fixes/${websiteId}`}>
          <Wrench />
          Ready-made code fixes
        </Link>

        <Link to={`/ai-solver/${websiteId}`}>
          <Sparkles />
          Solve issues with AI
        </Link>
      </div>

      {/* Clean SEO Pillar Score Summary */}
      {catList.length > 0 && (
        <section className="content-panel mt-4">
          <div className="panel-heading flex-wrap gap-2">
            <div>
              <h5>SEO health breakdown</h5>
              <p>
                Category scores across On-Page pillars, plus Off-Page SEO status.
              </p>
            </div>
            <div className="d-flex flex-wrap gap-2">
              <Link
                to={`/issues/${websiteId}?tab=on_page`}
                className="badge text-bg-light border text-dark text-decoration-none p-2"
              >
                On-Page issues: {summary.on_page_issues ?? allIssues.filter((i) => i.pillar !== "off_page" && i.category !== "Off-Page SEO").length}
              </Link>
              <Link
                to={`/issues/${websiteId}?tab=off_page`}
                className="badge text-bg-light border text-dark text-decoration-none p-2"
              >
                Off-Page issues: {offPage?.issues?.length ?? summary.off_page_issues ?? 0}
              </Link>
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

            <Link
              to={`/issues/${websiteId}?tab=off_page`}
              className="cat-score-box text-decoration-none"
            >
              <div className="d-flex justify-content-between align-items-baseline mb-2">
                <span>Off-Page SEO</span>
                <strong style={{ color: offPage?.score != null ? "#5856e8" : "#64748b" }}>
                  {offPage?.score != null ? `${offPage.score}/100` : "API Req."}
                </strong>
              </div>
              <small className="text-muted" style={{ fontSize: 11 }}>
                {offPage?.social_and_brand?.profiles_count
                  ? `${offPage.social_and_brand.profiles_count} social profile(s) checked →`
                  : "View Off-Page report →"}
              </small>
            </Link>
          </div>
        </section>
      )}
    </div>
  );
}
