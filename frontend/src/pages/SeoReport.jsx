import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import {
  AlertOctagon,
  AlertTriangle,
  ArrowLeft,
  BarChart3,
  Calendar,
  Download,
  FileText,
  FileWarning,
  Filter,
  Gauge,
  Globe,
  Lightbulb,
  Link2Off,
  RotateCcw,
  Share2,
  TrendingUp,
} from "lucide-react";

import { getAllSeoPages, getHistory, getReportById, getSeoReport, getSharedReport } from "../services/seoService";
import { downloadSeoReportPdf } from "../utils/pdfReportGenerator";
import {
  buildMetrics,
  buildPageRows,
  byOldest,
  categoryScores,
  compareWithPrevious,
  filterIssues,
  SEVERITIES,
  shortPath,
} from "../utils/reportData";
import TechStackCard from "../components/TechStackCard";
import Loading from "../components/Loading";
import EmptyState from "../components/EmptyState";
import { BarList, Card, dateTime, scoreColor, SEVERITY_COLORS, SeverityTag } from "../components/report/ReportParts";
import {
  DataFilesSection,
  HistorySection,
  IssuesSection,
  ModulesSection,
  OffPageSection,
  PagesSection,
  TrendCard,
} from "../components/report/ReportSections";
import SharePanel from "../components/report/SharePanel";
import "../styles/report.css";

const TABS = [
  ["overview", "Overview"],
  ["issues", "Issues and fixes"],
  ["pages", "Pages and keywords"],
  ["modules", "Modules"],
  ["offpage", "Off-page and local"],
  ["history", "History"],
  ["data", "Download data"],
];
const OWNER_TABS = ["history", "data"]; // not part of a shared link
const FILTER_TABS = ["overview", "issues", "pages"];

function Scorecard({ label, icon: Icon, color, value, unit, foot, side, small, alert }) {
  return (
    <div className="rpt-scorecard" style={{ "--rpt-accent": color }}>
      <div className="rpt-scorecard-label">
        <span>{label}</span>
        <Icon size={15} color={color} aria-hidden="true" />
      </div>
      <div className={`rpt-scorecard-value ${small ? "is-small" : ""}`} style={alert ? { color: "#c5221f" } : undefined}>
        {value}
        {unit && <span className="rpt-unit">{unit}</span>}
      </div>
      <div className="rpt-scorecard-foot">
        <span>{foot}</span>
        {side}
      </div>
    </div>
  );
}

function Delta({ value, goodWhenUp, since }) {
  const good = value === 0 ? "flat" : value > 0 === goodWhenUp ? "up" : "down";
  return (
    <span className={`rpt-delta ${good}`} title={`Compared with the audit of ${dateTime(since)}`}>
      {value > 0 ? `+${value}` : value === 0 ? "No change" : value}
    </span>
  );
}

/** shared: the public, view-only version behind a share link. */
export default function SeoReport({ shared = false }) {
  const { websiteId, token } = useParams();
  const [params, setParams] = useSearchParams();
  const wantedId = params.get("reportId") || "latest";
  const tabs = shared ? TABS.filter(([id]) => !OWNER_TABS.includes(id)) : TABS;
  const tab = tabs.some(([id]) => id === params.get("tab")) ? params.get("tab") : "overview";

  const [report, setReport] = useState(null);
  const [pages, setPages] = useState([]);
  const [pageTotal, setPageTotal] = useState(0);
  const [history, setHistory] = useState([]);
  const [severity, setSeverity] = useState("All");
  const [category, setCategory] = useState("All");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [sharing, setSharing] = useState(false);
  const loadedSite = useRef("");

  const setParam = (key, value) =>
    setParams(
      (old) => {
        const next = new URLSearchParams(old);
        if (value) next.set(key, value);
        else next.delete(key);
        return next;
      },
      { replace: true }
    );

  // The audit to show lives in the address, so a link or refresh opens the same one
  useEffect(() => {
    let active = true;
    if (loadedSite.current !== websiteId) {
      loadedSite.current = websiteId;
      setReport(null);
      setHistory([]);
    }
    setLoading(true);
    setError("");

    (async () => {
      try {
        if (shared) {
          const data = await getSharedReport(token);
          if (!active) return;
          setReport(data.report);
          setPages(data.pages || []);
          setPageTotal(data.pages?.length || 0);
          return;
        }
        const data = wantedId === "latest" ? await getSeoReport(websiteId) : await getReportById(wantedId);
        const found = data?.report || null;
        const [pageData, past] = await Promise.all([
          found ? getAllSeoPages(websiteId, found.id) : { pages: [], total: 0 },
          getHistory({ website_id: websiteId, sort_by: "created_at", sort_order: "desc", limit: 500 }),
        ].map((p) => Promise.resolve(p).catch(() => null)));
        if (!active) return;
        setReport(found);
        setPages(pageData?.pages || []);
        setPageTotal(pageData?.total || 0);
        setHistory([...(past?.reports || [])].sort(byOldest));
        setSeverity("All");
        setCategory("All");
        if (found && (!pageData || !past)) {
          setError(`Some data could not be loaded (${[!pageData && "pages", !past && "history"].filter(Boolean).join(" and ")}). Refresh to try again.`);
        }
      } catch (err) {
        if (active) setError(err.message || "Unable to load the SEO report.");
      } finally {
        if (active) setLoading(false);
      }
    })();

    return () => {
      active = false;
    };
  }, [websiteId, wantedId, shared, token]);

  const issues = useMemo(() => (Array.isArray(report?.issues) ? report.issues : []), [report]);
  const filtered = severity !== "All" || category !== "All";
  const shownIssues = useMemo(() => filterIssues(issues, severity, category), [issues, severity, category]);
  const metrics = useMemo(() => (report ? buildMetrics(report, pages) : null), [report, pages]);
  const pageRows = useMemo(() => buildPageRows(pages, shownIssues, filtered), [pages, shownIssues, filtered]);
  const previous = useMemo(() => compareWithPrevious(history, report?.id), [history, report]);
  const categories = useMemo(() => [...new Set(issues.map((i) => i.category).filter(Boolean))].sort(), [issues]);

  // Each chart ignores its own filter, so the other bars stay visible to click
  const severityBars = useMemo(() => {
    const list = filterIssues(issues, "All", category);
    return SEVERITIES.map((s) => ({
      key: s,
      label: s,
      value: list.filter((i) => i.severity === s).length,
      color: SEVERITY_COLORS[s],
    })).filter((b) => b.value);
  }, [issues, category]);

  const categoryBars = useMemo(() => {
    const list = filterIssues(issues, severity, "All");
    return categories
      .map((c) => ({ key: c, label: c, value: list.filter((i) => i.category === c).length }))
      .filter((b) => b.value)
      .sort((a, b) => b.value - a.value);
  }, [issues, severity, categories]);

  const pageBars = useMemo(
    () =>
      [...pageRows]
        .filter((p) => p.issues_shown)
        .sort((a, b) => b.issues_shown - a.issues_shown)
        .slice(0, 10)
        .map((p) => ({ key: p.url, label: shortPath(p.url, 34), title: p.url, value: p.issues_shown })),
    [pageRows]
  );

  const downloadPdf = () => {
    try {
      downloadSeoReportPdf(report, { pages, metrics });
    } catch (err) {
      setError(err.message || "Unable to download the PDF report.");
    }
  };

  if (loading && !report) return <Loading label="Loading SEO report..." />;

  if (!report) {
    return (
      <div className="fade-in">
        {error && <div className="alert alert-warning mb-3">{error}</div>}
        <section className="content-panel">
          <EmptyState
            title={error ? "This report could not be opened" : "No SEO report yet"}
            description={shared ? "Ask the person who sent it for a new link." : error ? "Go back and open another audit." : "Run an audit of this website first."}
          />
          {!shared && (
            <div className="text-center mt-2">
              <Link to={`/analysis/${websiteId}`} className="btn btn-sm btn-primary">
                Go to website audit
              </Link>
            </div>
          )}
        </section>
      </div>
    );
  }

  const isLatest = !history.length || history[history.length - 1].id === report.id;
  const urgent = shownIssues.filter((i) => i.severity === "Critical" || i.severity === "High").length;
  const improvements = report.recommended_improvements || [];

  return (
    <div className="fade-in">
      {error && <div className="alert alert-warning mb-3">{error}</div>}

      <div className="rpt-canvas" aria-busy={loading}>
        <header className="rpt-header">
          <div className="rpt-brand-row">
            <div className="rpt-logo-dots" aria-hidden="true">
              <span style={{ background: "#1a73e8" }} />
              <span style={{ background: "#ea4335" }} />
              <span style={{ background: "#fbbc04" }} />
              <span style={{ background: "#34a853" }} />
            </div>
            <div>
              <h2 className="rpt-title">SEO report</h2>
              <p className="rpt-subtitle">
                <strong>{report.website_url}</strong> · Audited {dateTime(report.created_at)}
                {!isLatest && " · Older audit"}
              </p>
            </div>
          </div>
          <div className="d-flex align-items-center flex-wrap gap-2">
            {!shared && (
              <>
                <Link to={`/analysis/${websiteId}`} className="btn btn-sm btn-outline-secondary px-3 py-2">
                  <ArrowLeft size={14} /> Back to audit
                </Link>
                <button
                  type="button"
                  className="btn btn-sm btn-outline-primary px-3 py-2"
                  aria-expanded={sharing}
                  onClick={() => setSharing((s) => !s)}
                >
                  <Share2 size={14} /> Share link
                </button>
              </>
            )}
            <button type="button" className="btn btn-sm btn-primary px-3 py-2" onClick={downloadPdf} disabled={loading}>
              <Download size={14} /> Download PDF
            </button>
          </div>
        </header>

        {sharing && !shared && <SharePanel report={report} />}

        <nav className="rpt-tabs" aria-label="Report pages">
          {tabs.map(([id, label]) => (
            <button
              key={id}
              type="button"
              className={tab === id ? "is-on" : ""}
              aria-current={tab === id ? "page" : undefined}
              onClick={() => setParam("tab", id === "overview" ? "" : id)}
            >
              {label}
            </button>
          ))}
        </nav>

        {(!shared || FILTER_TABS.includes(tab)) && (
        <div className="rpt-controls-bar">
          <div className="rpt-control-group">
            {!shared && (
            <label className="rpt-control-pill m-0">
              <Calendar size={13} aria-hidden="true" />
              <span>Audit:</span>
              <select
                value={isLatest ? "latest" : report.id}
                disabled={loading}
                onChange={(e) => setParam("reportId", e.target.value === "latest" ? "" : e.target.value)}
              >
                {!history.length && <option value="latest">{dateTime(report.created_at)}</option>}
                {[...history].reverse().map((h, i) => (
                  <option key={h.id} value={i === 0 ? "latest" : h.id}>
                    {dateTime(h.created_at)} · score {h.score}
                    {i === 0 ? " (latest)" : ""}
                  </option>
                ))}
              </select>
            </label>
            )}

            {FILTER_TABS.includes(tab) && (
              <>
                <label className="rpt-control-pill m-0">
                  <Filter size={13} aria-hidden="true" />
                  <span>Severity:</span>
                  <select value={severity} onChange={(e) => setSeverity(e.target.value)}>
                    <option value="All">All</option>
                    {SEVERITIES.map((s) => (
                      <option key={s}>{s}</option>
                    ))}
                  </select>
                </label>
                <label className="rpt-control-pill m-0">
                  <span>Category:</span>
                  <select value={category} onChange={(e) => setCategory(e.target.value)}>
                    <option value="All">All</option>
                    {categories.map((c) => (
                      <option key={c}>{c}</option>
                    ))}
                  </select>
                </label>
              </>
            )}
          </div>
          {loading && <span className="rpt-muted" role="status">Loading audit…</span>}
          {!loading && filtered && FILTER_TABS.includes(tab) && (
            <button
              type="button"
              className="btn btn-sm btn-link p-0"
              onClick={() => {
                setSeverity("All");
                setCategory("All");
              }}
            >
              <RotateCcw size={13} className="me-1" /> Clear filters
            </button>
          )}
        </div>
        )}

        {tab === "overview" && (
          <>
            <div className="rpt-scorecards-grid">
              <Scorecard
                label="SEO score"
                icon={TrendingUp}
                color="#1a73e8"
                value={metrics.score}
                unit="/100"
                foot={`Grade: ${metrics.grade}`}
                side={previous && <Delta value={previous.score} goodWhenUp since={previous.date} />}
              />
              <Scorecard
                label="Pages crawled"
                icon={FileText}
                color="#1e8e3e"
                value={metrics.pagesCrawled}
                foot={`${metrics.discovered} found · ${metrics.failed} failed`}
              />
              <Scorecard
                label="SEO issues"
                icon={FileWarning}
                color="#e37400"
                value={filtered ? shownIssues.length : metrics.issues}
                foot={filtered ? `Match your filters, of ${metrics.issues}` : "All severities"}
                side={!filtered && previous && <Delta value={previous.issues} goodWhenUp={false} since={previous.date} />}
              />
              <Scorecard
                label="Critical and high issues"
                icon={AlertOctagon}
                color="#d93025"
                value={filtered ? urgent : metrics.critical + metrics.high}
                alert={(filtered ? urgent : metrics.critical + metrics.high) > 0}
                foot={filtered ? "Match your filters" : `${metrics.critical} critical · ${metrics.high} high`}
              />
              <Scorecard
                label="Missing meta descriptions"
                icon={AlertTriangle}
                color="#e37400"
                value={metrics.missingMeta}
                alert={metrics.missingMeta > 0}
                foot="Pages without one"
              />
              <Scorecard
                label="Broken links"
                icon={Link2Off}
                color="#d93025"
                value={metrics.brokenLinks}
                alert={metrics.brokenLinks > 0}
                foot="Internal and external"
              />
              <Scorecard
                label="Server reply time"
                icon={Gauge}
                color="#1a73e8"
                value={metrics.ttfbMs ?? "—"}
                unit={metrics.ttfbMs != null ? " ms" : ""}
                foot={metrics.loadMs != null ? `Page download: ${metrics.loadMs} ms` : "Middle value of all pages"}
              />
              <Scorecard
                label="Google visitors"
                icon={Globe}
                color="#5f6368"
                small={metrics.organicTraffic == null}
                value={metrics.organicTraffic != null ? Number(metrics.organicTraffic).toLocaleString() : "Not connected"}
                foot={metrics.organicTraffic != null ? "From search" : "Needs Google Analytics"}
              />
            </div>

            <div className="rpt-two">
              <Card icon={AlertOctagon} title="Issues by severity" note="Click a bar to filter the report">
                {severityBars.length ? (
                  <BarList items={severityBars} selected={severity} onSelect={setSeverity} />
                ) : (
                  <div className="empty-state py-4">No issues here.</div>
                )}
              </Card>
              <Card icon={BarChart3} title="Issues by category" note="Click a bar to filter the report">
                {categoryBars.length ? (
                  <BarList items={categoryBars} selected={category} onSelect={setCategory} />
                ) : (
                  <div className="empty-state py-4">No issues here.</div>
                )}
              </Card>
              <Card icon={FileText} title="Pages with the most issues" note={filtered ? "Only issues that match your filters" : "Top 10"}>
                {pageBars.length ? (
                  <BarList items={pageBars} />
                ) : (
                  <div className="empty-state py-4">{pages.length ? "No page has these issues." : "No page data was saved for this audit."}</div>
                )}
              </Card>
              <Card icon={Gauge} title="Score by category" note="Out of 100. Higher is better.">
                <BarList
                  max={100}
                  items={categoryScores(report).map((c) => ({ key: c.key, label: c.name, value: c.score, color: scoreColor(c.score) }))}
                />
              </Card>
            </div>

            <div className="rpt-two">
              {!shared && <TrendCard history={history.length ? history : [{ ...report, seo_errors: metrics.issues }]} />}
              <Card icon={Lightbulb} title="Fix these first" note="The most useful fixes from this audit">
                {improvements.length ? (
                  <ol className="rpt-first">
                    {improvements.slice(0, 5).map((r) => (
                      <li key={r.title}>
                        <div className="d-flex align-items-center gap-2 flex-wrap">
                          <strong>{r.title}</strong>
                          <SeverityTag level={r.severity} />
                        </div>
                        <p>{r.recommendation}</p>
                      </li>
                    ))}
                  </ol>
                ) : (
                  <div className="empty-state py-4">Nothing urgent was found.</div>
                )}
              </Card>
            </div>

            {report.technologies?.technologies && <TechStackCard data={report.technologies} />}
          </>
        )}

        {tab === "issues" && <IssuesSection issues={shownIssues} websiteId={websiteId} isLatest={isLatest && !shared} />}
        {tab === "pages" && <PagesSection rows={pageRows} pages={pages} total={pageTotal} filtered={filtered} />}
        {tab === "modules" && <ModulesSection report={report} websiteId={websiteId} isLatest={isLatest && !shared} />}
        {tab === "offpage" && <OffPageSection report={report} />}
        {tab === "history" && (
          <HistorySection
            history={history}
            currentId={report.id}
            busy={loading}
            onOpen={(id) => setParam("reportId", id === history[history.length - 1]?.id ? "" : id)}
          />
        )}
        {tab === "data" && <DataFilesSection report={report} pages={pages} history={history} />}
      </div>
    </div>
  );
}
