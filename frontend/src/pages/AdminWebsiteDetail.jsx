import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Building2, ExternalLink, FileText, Globe, ListChecks, RefreshCw, Shield, User, Wrench } from "lucide-react";
import Loading from "../components/Loading";
import StatCard from "../components/StatCard";
import SavedReports from "../components/admin/SavedReports";
import TechStackCard from "../components/TechStackCard";
import { adminScanTechnologies, getAdminWebsiteDetail } from "../services/adminService";
import { OPTIMIZATION_MODULES, scoreTone } from "../utils/optimizationModules";

const CHECK_BADGE = { fail: "text-bg-danger", warn: "text-bg-warning", pass: "text-bg-success", info: "text-bg-light border text-dark" };

/** The customer's optimization module results, as the admin sees them. */
function ModuleResultsPanel({ om, websiteId }) {
  const [openId, setOpenId] = useState("");
  const results = om?.results || {};
  const audited = OPTIMIZATION_MODULES.filter((m) => results[m.id]);
  const fixLink = (
    <Link to={`/admin/websites/${websiteId}/modules`} className="btn btn-sm btn-primary">
      <Wrench size={14} /> Audit &amp; fix modules
    </Link>
  );
  if (!audited.length) {
    return (
      <section className="content-panel mb-3 d-flex flex-wrap align-items-center justify-content-between gap-2">
        <div>
          <h5 className="mb-1">Optimization modules</h5>
          <small className="text-muted">No module results yet. Run SEO, GEO, AEO and the other modules on this website.</small>
        </div>
        {fixLink}
      </section>
    );
  }
  const current = openId ? results[openId] : null;
  const order = { fail: 0, warn: 1, info: 2, pass: 3 };

  return (
    <section className="content-panel mb-3">
      <div className="d-flex justify-content-between align-items-start flex-wrap gap-2">
        <h5 className="mb-1">Optimization modules</h5>
        {fixLink}
      </div>
      <p className="text-muted small mb-3">
        {audited.length} module(s) in the latest audit{om.overall_score != null ? ` · overall ${om.overall_score}/100` : ""}. Click a module to see its checks.
      </p>
      <div className="module-grid compact">
        {audited.map((m) => {
          const r = results[m.id];
          const Icon = m.icon;
          return (
            <button key={m.id} type="button" className="module-card text-start"
              style={openId === m.id ? { borderColor: "#5856e8" } : undefined}
              onClick={() => setOpenId(openId === m.id ? "" : m.id)}>
              <div className="module-card-top">
                <span className="module-card-icon"><Icon size={16} /></span>
                <span className="module-card-score" style={{ color: scoreTone(r.score) }}>{r.score ?? "N/A"}</span>
              </div>
              <strong>{m.short}</strong>
              <small className="module-card-counts">{r.failed} failed · {r.warnings} warn</small>
            </button>
          );
        })}
      </div>
      {current && (
        <div className="mt-3">
          {[...current.checks].sort((a, b) => order[a.status] - order[b.status]).map((c) => (
            <div key={c.id} className={`module-check status-${c.status}`}>
              <div className="module-check-head">
                <span className={`badge rounded-pill ${CHECK_BADGE[c.status]}`}>{c.status}</span>
                <strong>{c.title}</strong>
                <span className="module-check-detail">{c.detail}{c.fix ? ` Fix: ${c.fix}` : ""}</span>
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

const fmtDate = (v) => (v ? new Date(v).toLocaleString() : "—");

const SEVERITY_BADGE = {
  Critical: "text-bg-danger",
  High: "text-bg-danger",
  Medium: "text-bg-warning",
  Low: "text-bg-info",
  Info: "text-bg-secondary",
};

const CATEGORY_LABELS = {
  overall: "Overall",
  on_page: "On-Page",
  technical: "Technical",
  performance: "Performance",
  mobile: "Mobile",
  link: "Links",
  image: "Images",
  advanced: "Advanced",
  off_page: "Off-Page",
};

function scoreClass(score) {
  if (typeof score !== "number") return "text-muted";
  if (score >= 75) return "text-success";
  if (score >= 50) return "text-warning";
  return "text-danger";
}

export default function AdminWebsiteDetail() {
  const { websiteId } = useParams();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState("issues");
  const [scan, setScan] = useState({ busy: false, error: "" });
  const [severity, setSeverity] = useState("all");

  useEffect(() => {
    getAdminWebsiteDetail(websiteId).then(setData).catch((e) => setError(e.message));
  }, [websiteId]);

  const checkTechnology = async () => {
    setScan({ busy: true, error: "" });
    try {
      const { technologies } = await adminScanTechnologies(websiteId);
      setData((d) => ({ ...d, latest_report: { ...d.latest_report, technologies } }));
      setScan({ busy: false, error: "" });
    } catch (e) {
      setScan({ busy: false, error: e.message });
    }
  };

  if (error) {
    return (
      <div className="fade-in">
        <Link to="/admin/websites"className="btn btn-sm btn-outline-secondary mb-3"><ArrowLeft size={14} /> Back</Link>
        <div className="alert alert-danger">{error}</div>
      </div>
    );
  }
  if (!data) return <Loading label="Loading website..." />;

  const { website, owner, latest_report: rep } = data;
  const issues = (rep?.issues || []).filter((i) => severity === "all" || i.severity === severity);
  const cats = Object.entries(rep?.category_scores || {}).filter(([k, v]) => k !== "content" && typeof v === "number");

  return (
    <div className="fade-in">
      <div className="page-heading">
        <div>
          <Link to="/admin/websites"className="btn btn-sm btn-outline-secondary mb-2"><ArrowLeft size={14} /> Admin dashboard</Link>
          <span className="eyebrow d-block"><Shield size={12} className="me-1" />WEBSITE DETAIL · SUPER ADMIN</span>
          <h2>{website.name || website.url}</h2>
          <p>
            <a href={website.url} target="_blank" rel="noreferrer">{website.url} <ExternalLink size={12} /></a>
            {" · "}Added {fmtDate(website.created_at)}
          </p>
        </div>
      </div>

      {/* Owner & company */}
      {owner && (
        <section className="content-panel mb-3">
          <div className="d-flex flex-wrap align-items-center gap-4">
            <div className="d-flex align-items-center gap-2">
              <Building2 size={18} style={{ color: "#5856e8" }} />
              <div>
                <small className="text-muted d-block">Company</small>
                <strong>{owner.company || "No company"}</strong>
              </div>
            </div>
            <div className="d-flex align-items-center gap-2">
              <User size={18} style={{ color: "#5856e8" }} />
              <div>
                <small className="text-muted d-block">Owner</small>
                <Link to={`/admin/users/${owner.id}`} className="fw-bold">{owner.name}</Link>
                <small className="text-muted ms-2">{owner.email}</small>
              </div>
            </div>
            <div>
              <small className="text-muted d-block">Plan</small>
              <strong className="text-capitalize">{owner.subscription?.effective_plan || owner.subscription?.plan}</strong>
            </div>
            <div>
              <small className="text-muted d-block">Account</small>
              <span className={`badge rounded-pill ${owner.account_status === "suspended" ? "text-bg-danger" : "text-bg-success"}`}>
                {owner.account_status}
              </span>
            </div>
          </div>
        </section>
      )}

      {!rep ? (
        <section className="content-panel text-center text-muted py-5">
          <Globe size={28} className="mb-2" />
          <div className="mb-3">No SEO audit has been run for this website yet.</div>
          <Link to={`/admin/websites/${websiteId}/modules`} className="btn btn-sm btn-primary">
            <Wrench size={14} /> Audit &amp; fix modules
          </Link>
        </section>
      ) : (
        <>
          <div className="stats-grid mb-3">
            <StatCard label="Latest SEO Score" icon={Globe}
              value={<span className={scoreClass(rep.score)}>{rep.score ?? "—"}</span>}
              note={`Grade: ${rep.grade || "—"} · ${fmtDate(rep.created_at)}`} />
            <StatCard label="Pages Scanned" value={rep.pages_scanned} icon={FileText} tone="purple" />
            <StatCard label="Issues Found" value={rep.total_issues} icon={ListChecks} tone="orange"
              note={`Critical ${rep.summary?.critical ?? 0} · High ${rep.summary?.high ?? 0} · Medium ${rep.summary?.medium ?? 0}`} />
            <StatCard label="Audits Run" value={data.report_history.length} icon={FileText} tone="green"
              note={`Crawl jobs: ${data.crawl_jobs.length}`} />
          </div>

          <div className="d-flex flex-wrap align-items-center justify-content-end gap-2 mb-2">
            {scan.error && <small className="text-danger" role="alert">{scan.error}</small>}
            <button type="button" className="btn btn-sm btn-outline-secondary" disabled={scan.busy} onClick={checkTechnology}>
              <RefreshCw size={14} /> {scan.busy ? "Checking..." : "Check technology again"}
            </button>
          </div>
          {rep.technologies && <TechStackCard data={rep.technologies} className="mb-3" />}

          <ModuleResultsPanel om={rep.optimization_modules} websiteId={websiteId} />

          {cats.length > 0 && (
            <section className="content-panel mb-3">
              <h5 className="mb-3">Category scores</h5>
              <div className="cat-scores-grid">
                {cats.map(([k, v]) => (
                  <div key={k} className="cat-score-box d-flex justify-content-between align-items-center">
                    <span>{CATEGORY_LABELS[k] || k}</span>
                    <strong className={scoreClass(v)}>{v}</strong>
                  </div>
                ))}
              </div>
            </section>
          )}
        </>
      )}

      <div className="solver-tabs mb-3" role="tablist">
        {[
          ["issues", `Issues (${rep?.total_issues ?? 0})`],
          ["history", `Report history (${data.report_history.length})`],
          ["crawls", `Crawl jobs (${data.crawl_jobs.length})`],
        ].map(([id, label]) => (
          <button key={id} type="button" className={`solver-tab ${tab === id ? "active" : ""}`} onClick={() => setTab(id)}>
            {label}
          </button>
        ))}
      </div>

      <section className="content-panel">
        {tab === "issues" && (
          <>
            <div className="d-flex justify-content-end mb-2">
              <select className="form-select form-select-sm" style={{ width: "auto" }} value={severity}
                onChange={(e) => setSeverity(e.target.value)} aria-label="Filter by severity">
                <option value="all">All severities</option>
                {["Critical", "High", "Medium", "Low", "Info"].map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </div>
            <div className="table-responsive">
              <table className="table align-middle issue-table mb-0">
                <thead><tr><th>Severity</th><th>Issue</th><th>Category</th><th>Pages</th><th>Suggested fix</th></tr></thead>
                <tbody>
                  {issues.length === 0 && <tr><td colSpan="5" className="text-center text-muted py-4">No issues</td></tr>}
                  {issues.map((i, idx) => (
                    <tr key={idx}>
                      <td><span className={`badge ${SEVERITY_BADGE[i.severity] || "text-bg-light"}`}>{i.severity}</span></td>
                      <td className="fw-semibold text-dark">{i.title}</td>
                      <td>{i.category}</td>
                      <td>{i.affected_count}</td>
                      <td style={{ maxWidth: 360 }}>{i.suggested_fix}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {rep && rep.total_issues > rep.issues.length && (
              <small className="text-muted d-block mt-2">Showing the first {rep.issues.length} of {rep.total_issues} issues.</small>
            )}
          </>
        )}

        {tab === "history" && <SavedReports websiteId={websiteId} />}

        {tab === "crawls" && (
          <div className="table-responsive">
            <table className="table align-middle issue-table mb-0">
              <thead><tr><th>Started</th><th>Status</th><th>Pages crawled</th><th>Failed</th><th>Error</th></tr></thead>
              <tbody>
                {data.crawl_jobs.length === 0 && <tr><td colSpan="5" className="text-center text-muted py-4">No crawl jobs</td></tr>}
                {data.crawl_jobs.map((j) => (
                  <tr key={j.id}>
                    <td>{fmtDate(j.started_at)}</td>
                    <td className="text-capitalize">{j.status}</td>
                    <td>{j.crawled_urls}</td>
                    <td>{j.failed_urls}</td>
                    <td className="text-danger small">{j.error}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
