import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ClipboardCopy,
  Globe,
  Info,
  Lock,
  Play,
  Plus,
  Sparkles,
  XCircle,
} from "lucide-react";

import { addWebsite, getWebsites } from "../services/websiteService";
import {
  getCrawlStatus,
  getModuleAiFix,
  getModuleCatalog,
  getModuleResults,
  startCrawl,
} from "../services/seoService";
import { useAuth } from "../hooks/useAuth";
import Loading from "../components/Loading";
import EmptyState from "../components/EmptyState";
import ModulePicker from "../components/ModulePicker";
import PlatformGuide from "../components/PlatformGuide";
import {
  adminGetModuleAuditStatus,
  adminGetWebsiteModules,
  adminModuleAiFix,
  adminRunModuleAudit,
  getAdminWebsites,
} from "../services/adminService";
import {
  OPTIMIZATION_MODULES,
  findModule,
  loadSavedModules,
  saveModules,
  scoreTone,
} from "../utils/optimizationModules";

const STATUS = {
  fail: { label: "Fail", icon: XCircle, cls: "text-bg-danger" },
  warn: { label: "Warning", icon: AlertTriangle, cls: "text-bg-warning" },
  pass: { label: "Pass", icon: CheckCircle2, cls: "text-bg-success" },
  info: { label: "Info", icon: Info, cls: "text-bg-light border text-dark" },
};
const STATUS_ORDER = { fail: 0, warn: 1, info: 2, pass: 3 };

function CopyButton({ text }) {
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      className="btn btn-sm btn-outline-secondary"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setDone(true);
          setTimeout(() => setDone(false), 1500);
        } catch {
          /* clipboard blocked: user can still select the text */
        }
      }}
    >
      <ClipboardCopy size={13} /> {done ? "Copied" : "Copy"}
    </button>
  );
}

function CheckRow({ check, platform, onAiFix, aiBusy }) {
  const st = STATUS[check.status] || STATUS.info;
  const Icon = st.icon;
  const [open, setOpen] = useState(check.status === "fail");
  const actionable = check.status === "fail" || check.status === "warn";

  return (
    <div className={`module-check status-${check.status}`}>
      <button type="button" className="module-check-head" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        <span className={`badge rounded-pill ${st.cls}`}><Icon size={12} /> {st.label}</span>
        <strong>{check.title}</strong>
        <span className="module-check-detail">{check.detail}</span>
      </button>
      {open && (
        <div className="module-check-body">
          {check.fix && (
            <p className="mb-2"><strong>How to fix: </strong>{check.fix}</p>
          )}
          {check.sample_urls?.length > 0 && (
            <div className="mb-2">
              <small className="text-muted d-block mb-1">Affected ({check.affected}){check.affected > check.sample_urls.length ? `, first ${check.sample_urls.length}` : ""}:</small>
              <ul className="module-url-list">
                {check.sample_urls.map((u) => (
                  <li key={u}><a href={u} target="_blank" rel="noreferrer">{u}</a></li>
                ))}
              </ul>
            </div>
          )}
          {check.guide?.recommended && (
            <div className="mb-3">
              <PlatformGuide guide={check.guide} platformName={platform?.name} />
            </div>
          )}
          {check.snippet && !check.guide?.recommended && (
            <div className="mb-2">
              <div className="d-flex justify-content-between align-items-center mb-1">
                <small className="text-muted">Ready-to-use fix ({check.snippet_lang || "code"}), generated from your site:</small>
                <CopyButton text={check.snippet} />
              </div>
              <pre className="module-snippet">{check.snippet}</pre>
            </div>
          )}
          {actionable && (
            <button type="button" className="btn btn-sm btn-outline-primary" disabled={aiBusy} onClick={() => onAiFix(check.id)}>
              <Sparkles size={13} /> Fix this with AI
            </button>
          )}
        </div>
      )}
    </div>
  );
}

// Data sources for the customer panel and the super admin panel
const SOURCES = {
  user: {
    listWebsites: async () => {
      const w = await getWebsites();
      return (Array.isArray(w) ? w : w.websites || []).map((x) => ({ id: x._id || x.id, label: x.name || x.url }));
    },
    results: getModuleResults,
    aiFix: getModuleAiFix,
    base: (wid) => `/modules/${wid}`,
    runAudit: (wid, modules, max_pages) => startCrawl(wid, { modules, max_pages }),
    status: getCrawlStatus,
    auditNote: "Each audit counts towards your plan's report limit.",
  },
  admin: {
    listWebsites: async () => {
      const w = await getAdminWebsites({ limit: 200 });
      return (w.websites || []).map((x) => ({ id: x.id, label: `${x.website_url} · ${x.owner_email || x.website_owner}` }));
    },
    results: adminGetWebsiteModules,
    aiFix: adminModuleAiFix,
    base: (wid) => `/admin/websites/${wid}/modules`,
    runAudit: adminRunModuleAudit,
    status: adminGetModuleAuditStatus,
    auditNote: "Saved to the customer's account; not counted against their plan limit.",
  },
};

const ACTIVE = new Set(["queued", "running", "analyzing", "stopping"]);

/** Choose modules and run an audit on a website, with live progress (customer and admin). */
function AuditRunner({ websiteId, access, onDone, src, admin }) {
  const [modules, setModulesState] = useState(() => (admin ? OPTIMIZATION_MODULES.map((m) => m.id) : loadSavedModules()));
  const setModules = (v) => {
    setModulesState(v);
    if (!admin && Array.isArray(v)) saveModules(v);
  };
  const [maxPages, setMaxPages] = useState(25);
  const [job, setJob] = useState(null);
  const [err, setErr] = useState("");
  const running = job && ACTIVE.has(job.status);

  useEffect(() => {
    const allowed = OPTIMIZATION_MODULES.filter((m) => access[m.id]?.allowed !== false).map((m) => m.id);
    setModulesState((cur) => cur.filter((id) => allowed.includes(id)).length ? cur.filter((id) => allowed.includes(id)) : allowed);
  }, [access]);

  useEffect(() => {
    src.status(websiteId).then((s) => ACTIVE.has(s?.status) && setJob(s)).catch(() => {});
  }, [websiteId, src]);

  useEffect(() => {
    if (!running) return undefined;
    const t = setInterval(async () => {
      try {
        const s = await src.status(websiteId);
        setJob(s);
        if (!ACTIVE.has(s.status)) {
          clearInterval(t);
          if (s.status === "failed") setErr(s.error || "The audit failed.");
          else onDone();
        }
      } catch (e) {
        setErr(e.message);
      }
    }, 1500);
    return () => clearInterval(t);
  }, [running, websiteId, onDone, src]);

  const start = async () => {
    setErr("");
    try {
      const res = await src.runAudit(websiteId, modules, maxPages);
      if (res.progress) setJob(res.progress);
      else onDone();
    } catch (e) {
      setErr(e.message);
    }
  };

  return (
    <>
      <ModulePicker value={modules} onChange={setModules} disabled={running} access={access} />
      <div className="d-flex flex-wrap align-items-center gap-2 mb-4">
        <select className="form-select form-select-sm" style={{ width: "auto" }} value={maxPages} disabled={running}
          aria-label="Page limit" onChange={(e) => setMaxPages(Number(e.target.value))}>
          {[10, 25, 50, 100, 250, 0].map((n) => <option key={n} value={n}>{n ? `Up to ${n} pages` : "All pages"}</option>)}
        </select>
        <button type="button" className="btn btn-sm btn-primary" disabled={running} onClick={start}>
          <Play size={14} /> {running ? "Auditing…" : `Run audit (${modules.length} module${modules.length === 1 ? "" : "s"})`}
        </button>
        <small className="text-muted">{src.auditNote}</small>
      </div>
      {running && (
        <div className="crawl-progress-card mb-4">
          <div className="d-flex justify-content-between mb-2">
            <strong><span className="spinner-border spinner-border-sm text-primary me-2" />
              {job.status === "analyzing" ? "Running module checks…" : "Crawling pages…"}</strong>
            <span className="badge text-bg-primary">{job.progress_percent ?? 0}%</span>
          </div>
          <div className="progress" style={{ height: 8 }}>
            <div className="progress-bar progress-bar-striped progress-bar-animated" style={{ width: `${Math.max(4, job.progress_percent ?? 0)}%` }} />
          </div>
          <small className="text-muted d-block mt-2">{job.crawled_urls ?? 0} pages crawled · {job.current_url || ""}</small>
        </div>
      )}
      {err && <div className="alert alert-warning">{err}</div>}
    </>
  );
}

export default function Modules({ admin = false }) {
  const { websiteId, moduleId } = useParams();
  const navigate = useNavigate();
  const { refreshUser } = useAuth();
  const src = admin ? SOURCES.admin : SOURCES.user;

  const [websites, setWebsites] = useState([]);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("issues");
  const [ai, setAi] = useState({ busy: false, answer: "", error: "", target: "" });
  const [reload, setReload] = useState(0);
  const [catalog, setCatalog] = useState([]);
  const [newUrl, setNewUrl] = useState("");
  const [adding, setAdding] = useState(false);
  const [addErr, setAddErr] = useState("");

  // Customer with no website chosen: still show the modules (with plan locks)
  useEffect(() => {
    if (admin || websiteId) return;
    getModuleCatalog().then((d) => setCatalog(d.modules || [])).catch(() => {});
  }, [admin, websiteId]);

  const addSite = async (e) => {
    e.preventDefault();
    setAddErr("");
    let url = newUrl.trim();
    if (!url) return;
    if (!/^https?:\/\//i.test(url)) url = `https://${url}`;
    setAdding(true);
    try {
      const res = await addWebsite({ url });
      const id = res?.website?.id || res?.id;
      setNewUrl("");
      if (id) navigate(src.base(id));
    } catch (err) {
      setAddErr(err.message);
    } finally {
      setAdding(false);
    }
  };

  useEffect(() => {
    (async () => {
      try {
        const list = await src.listWebsites();
        setWebsites(list);
        if (!admin && !websiteId && list.length >= 1) {
          navigate(src.base(list[0].id), { replace: true });
        }
      } catch (e) {
        setError(e.message);
      }
    })();
  }, [websiteId, navigate, admin, src]);

  useEffect(() => {
    if (!websiteId) {
      setLoading(false);
      return;
    }
    if (!reload) setLoading(true);
    setError("");
    src.results(websiteId)
      .then(setData)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [websiteId, reload, src]);

  const onAuditDone = useCallback(() => setReload((n) => n + 1), []);

  useEffect(() => setAi({ busy: false, answer: "", error: "", target: "" }), [moduleId]);

  const results = data?.results || {};
  const access = useMemo(
    () => Object.fromEntries(((websiteId ? data?.modules : catalog) || []).map((m) => [m.id, m])),
    [data, catalog, websiteId]
  );
  const locked = moduleId && access[moduleId]?.allowed === false;
  const current = moduleId ? results[moduleId] : null;
  const meta = moduleId ? findModule(moduleId) : null;

  const checks = useMemo(() => {
    const list = [...(current?.checks || [])].sort((a, b) => STATUS_ORDER[a.status] - STATUS_ORDER[b.status]);
    return filter === "issues" ? list.filter((c) => c.status === "fail" || c.status === "warn") : list;
  }, [current, filter]);

  const runAiFix = async (checkId = null) => {
    setAi({ busy: true, answer: "", error: "", target: checkId || "" });
    try {
      const res = await src.aiFix(websiteId, moduleId, checkId);
      setAi({ busy: false, answer: res.answer, error: "", target: checkId || "", credits: res.credits_remaining });
      if (!admin) refreshUser?.();
    } catch (e) {
      setAi({ busy: false, answer: "", error: e.message, target: checkId || "" });
    }
  };

  const websiteSelect = (
    <select
      className="form-select form-select-sm"
      style={{ width: "auto", minWidth: 220 }}
      value={websiteId || ""}
      aria-label="Website"
      onChange={(e) => navigate(`${src.base(e.target.value)}${moduleId ? `/${moduleId}` : ""}`)}
    >
      <option value="" disabled>Choose a website…</option>
      {websites.map((w) => (
        <option key={w.id} value={w.id}>{w.label}</option>
      ))}
    </select>
  );

  if (loading) return <Loading label="Loading optimization modules..." />;

  const addForm = (
    <form className="content-panel mb-4" onSubmit={addSite}>
      <h5 className="mb-1"><Globe size={16} className="me-1 text-primary" />
        {websites.length ? "Add another website" : "Add your website to start"}</h5>
      <p className="text-muted small mb-3">Enter your site address, then choose the modules and run the audit on the next screen.</p>
      <div className="d-flex flex-wrap gap-2">
        <input
          type="text"
          className="form-control"
          style={{ maxWidth: 420 }}
          placeholder="www.yourwebsite.com"
          aria-label="Website address"
          value={newUrl}
          onChange={(e) => setNewUrl(e.target.value)}
          required
        />
        <button type="submit" className="btn btn-primary" disabled={adding || !newUrl.trim()}>
          <Plus size={16} /> {adding ? "Adding…" : "Add website"}
        </button>
      </div>
      {addErr && <div className="alert alert-warning mt-3 mb-0">{addErr}</div>}
    </form>
  );

  // ---- No website chosen (customer)
  if (!websiteId) {
    return (
      <div className="fade-in">
        <div className="page-heading">
          <div>
            <span className="eyebrow">OPTIMIZATION MODULES</span>
            <h2>SEO, GEO, AEO and {OPTIMIZATION_MODULES.length - 3} more</h2>
            <p>Audit your website across {OPTIMIZATION_MODULES.length} search and AI-visibility modules, then fix every failing check.</p>
          </div>
          {websites.length > 0 && websiteSelect}
        </div>
        {error && <div className="alert alert-warning">{error}</div>}
        {addForm}
        <div className="module-grid">
          {OPTIMIZATION_MODULES.filter((m) => access[m.id]?.enabled !== false).map((m) => {
            const Icon = m.icon;
            const isLocked = access[m.id]?.allowed === false;
            const info = access[m.id];
            return (
              <div key={m.id} className={`module-card not-run ${isLocked ? "locked" : ""}`}>
                <div className="module-card-top">
                  <span className="module-card-icon"><Icon size={18} /></span>
                  <span className="module-card-no">{isLocked && <Lock size={13} />} {m.no}</span>
                </div>
                <strong>{m.short}</strong>
                <small>{m.name}</small>
                {info?.description && <small className="mt-1">{info.description}</small>}
                <small className={`module-card-counts ${isLocked ? "text-primary fw-semibold" : ""}`}>
                  {isLocked ? <Link to="/billing">Upgrade your plan to unlock →</Link> : "Included in your plan"}
                </small>
              </div>
            );
          })}
        </div>
      </div>
    );
  }

  const audited = Object.keys(results).length > 0;

  // ---- Module detail
  if (moduleId && meta) {
    const Icon = meta.icon;
    return (
      <div className="fade-in">
        <Link to={src.base(websiteId)} className="btn btn-sm btn-outline-secondary mb-3"><ArrowLeft size={14} /> All modules</Link>
        <div className="page-heading">
          <div>
            <span className="eyebrow">MODULE {meta.no} · {meta.short}</span>
            <h2><Icon size={22} className="me-2 text-primary" />{meta.name}</h2>
            <p>{current?.description || data?.website_url}</p>
          </div>
          {websiteSelect}
        </div>

        {error && <div className="alert alert-warning">{error}</div>}

        {locked ? (
          <div className="alert alert-info d-flex align-items-center gap-2 flex-wrap">
            <Lock size={16} />
            {access[moduleId]?.reason === "disabled"
              ? `${meta.short} is not available right now.`
              : <>{meta.short} is not included in your plan. <Link to="/billing">Upgrade to unlock it</Link>.</>}
          </div>
        ) : !current ? (
          <EmptyState
            title={`${meta.short} was not part of the latest audit`}
            description="Run a new analysis with this module selected."
          />
        ) : (
          <>
            <div className="module-summary content-panel mb-4">
              <div className="module-score" style={{ color: scoreTone(current.score) }}>
                {current.score ?? "N/A"}
                {current.score != null && <small>/100 · {current.grade}</small>}
              </div>
              <div className="module-counts">
                <span className="text-danger"><XCircle size={15} /> {current.failed} failed</span>
                <span className="text-warning"><AlertTriangle size={15} /> {current.warnings} warnings</span>
                <span className="text-success"><CheckCircle2 size={15} /> {current.passed} passed</span>
              </div>
              <div className="ms-auto d-flex flex-wrap gap-2">
                <Link to={src.base(websiteId)} className="btn btn-sm btn-outline-secondary"><Play size={13} /> Re-run audit</Link>
                <button type="button" className="btn btn-sm btn-primary" disabled={ai.busy || current.failed + current.warnings === 0}
                  onClick={() => runAiFix(null)}>
                  <Sparkles size={14} /> {ai.busy && !ai.target ? "Generating…" : "AI fix plan for all issues"}
                </button>
              </div>
            </div>

            {(ai.busy || ai.answer || ai.error) && (
              <section className="content-panel mb-4">
                <h5 className="mb-2"><Sparkles size={16} className="me-1 text-primary" />
                  AI fix plan{ai.target ? `: ${current.checks.find((c) => c.id === ai.target)?.title || ""}` : ` for ${meta.short}`}
                </h5>
                {ai.busy && <div className="d-flex align-items-center gap-2"><div className="spinner-border spinner-border-sm text-primary" /> Writing your fix plan… this can take a minute.</div>}
                {ai.error && <div className="alert alert-warning mb-0">{ai.error}</div>}
                {ai.answer && (
                  <>
                    <pre className="solver-qa-a">{ai.answer}</pre>
                    <div className="d-flex gap-2 align-items-center">
                      <CopyButton text={ai.answer} />
                      {ai.credits != null && <small className="text-muted">Credits remaining: {ai.credits}</small>}
                    </div>
                  </>
                )}
              </section>
            )}

            <section className="content-panel">
              <div className="panel-heading flex-wrap gap-2">
                <div>
                  <h5>Checks</h5>
                  <p>Open a check to see the affected pages, how to fix it and a ready-to-paste fix.</p>
                </div>
                <div className="btn-group btn-group-sm">
                  <button type="button" className={`btn ${filter === "issues" ? "btn-primary" : "btn-outline-secondary"}`} onClick={() => setFilter("issues")}>
                    Issues ({current.failed + current.warnings})
                  </button>
                  <button type="button" className={`btn ${filter === "all" ? "btn-primary" : "btn-outline-secondary"}`} onClick={() => setFilter("all")}>
                    All checks ({current.checks.length})
                  </button>
                </div>
              </div>
              {checks.length ? (
                checks.map((c) => <CheckRow key={c.id} check={c} platform={data?.platform} onAiFix={runAiFix} aiBusy={ai.busy} />)
              ) : (
                <div className="empty-state py-3">No issues in this module. Nice work.</div>
              )}
            </section>
          </>
        )}
      </div>
    );
  }

  // ---- Module overview grid
  return (
    <div className="fade-in">
      <div className="page-heading">
        <div>
          <span className="eyebrow">{admin ? "ADMIN · AUDIT & FIX MODULES" : "OPTIMIZATION MODULES"}</span>
          <h2>Search & AI visibility</h2>
          <p>
            {data?.website_url}
            {admin && data?.owner?.email ? ` · owner ${data.owner.email} (${data.owner.plan || "basic"})` : ""}
            {data?.created_at ? ` · last audit ${new Date(data.created_at).toLocaleString()}` : ""}
            {data?.overall_score != null ? ` · overall ${data.overall_score}/100` : ""}
          </p>
        </div>
        <div className="d-flex gap-2 flex-wrap">
          {websiteSelect}
          {admin ? (
            <Link to={`/admin/websites/${websiteId}`} className="btn btn-sm btn-outline-secondary">Website details</Link>
          ) : (
            <Link to={`/analysis/${websiteId}`} className="btn btn-sm btn-outline-secondary">Full SEO report</Link>
          )}
        </div>
      </div>

      {error && <div className="alert alert-warning">{error}</div>}
      <AuditRunner websiteId={websiteId} access={access} onDone={onAuditDone} src={src} admin={admin} />
      {!audited && <div className="alert alert-info">No module results yet. Choose the modules above and run the audit.</div>}

      <div className="module-grid">
        {OPTIMIZATION_MODULES.filter((m) => access[m.id]?.enabled !== false).map((m) => {
          const r = results[m.id];
          const Icon = m.icon;
          if (access[m.id]?.allowed === false) {
            return (
              <Link key={m.id} to="/billing" className="module-card not-run locked" title="Not included in your plan">
                <div className="module-card-top">
                  <span className="module-card-icon"><Icon size={18} /></span>
                  <span className="module-card-no"><Lock size={13} /> {m.no}</span>
                </div>
                <strong>{m.short}</strong>
                <small>{m.name}</small>
                <small className="module-card-counts text-primary fw-semibold">Upgrade your plan to unlock →</small>
              </Link>
            );
          }
          return (
            <Link key={m.id} to={`${src.base(websiteId)}/${m.id}`} className={`module-card ${r ? "" : "not-run"}`}>
              <div className="module-card-top">
                <span className="module-card-icon"><Icon size={18} /></span>
                <span className="module-card-no">{m.no}</span>
              </div>
              <strong>{m.short}</strong>
              <small>{m.name}</small>
              {r ? (
                <>
                  <div className="module-card-score" style={{ color: scoreTone(r.score) }}>
                    {r.score != null ? `${r.score}/100` : "N/A"}
                  </div>
                  <div className="progress" style={{ height: 6 }}>
                    <div className="progress-bar" style={{ width: `${r.score ?? 0}%`, backgroundColor: scoreTone(r.score) }} />
                  </div>
                  <small className="module-card-counts">
                    {r.failed} failed · {r.warnings} warnings · {r.passed} passed
                  </small>
                </>
              ) : (
                <small className="module-card-counts">Not audited yet</small>
              )}
            </Link>
          );
        })}
      </div>
    </div>
  );
}
