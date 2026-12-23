import { Fragment, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ChevronDown, ChevronRight, Save, Wrench } from "lucide-react";

import { getAdminWebsites, getModuleConfig, getModuleStats, saveModuleConfig } from "../../services/adminService";
import Loading from "../Loading";
import { OPTIMIZATION_MODULES, scoreTone } from "../../utils/optimizationModules";
import { PLAN_LABELS } from "../../utils/planColors";

const PERIODS = [30, 90, 365];

/** Super admin: switch modules on/off, choose plans per module, and see how customers score. */
export default function ModulesAdminTab() {
  const [config, setConfig] = useState(null);
  const [plans, setPlans] = useState([]);
  const [original, setOriginal] = useState("");
  const [stats, setStats] = useState(null);
  const [days, setDays] = useState(90);
  const [open, setOpen] = useState("");
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState({ type: "", text: "" });
  const [websites, setWebsites] = useState([]);
  const [site, setSite] = useState("");
  const navigate = useNavigate();

  useEffect(() => {
    getAdminWebsites({ limit: 200 }).then((d) => setWebsites(d.websites || [])).catch(() => {});
  }, []);

  useEffect(() => {
    getModuleConfig()
      .then((d) => {
        setConfig(d.modules);
        setPlans(d.plans);
        setOriginal(JSON.stringify(d.modules));
      })
      .catch((e) => setMsg({ type: "danger", text: e.message }));
  }, []);

  useEffect(() => {
    setStats(null);
    getModuleStats(days)
      .then(setStats)
      .catch((e) => setMsg({ type: "danger", text: e.message }));
  }, [days]);

  const dirty = config && JSON.stringify(config) !== original;
  const statsById = useMemo(
    () => Object.fromEntries((stats?.modules || []).map((m) => [m.id, m])),
    [stats]
  );

  const update = (id, patch) => setConfig((c) => ({ ...c, [id]: { ...c[id], ...patch } }));
  const togglePlan = (id, plan) => {
    const cur = config[id].plans;
    update(id, { plans: cur.includes(plan) ? cur.filter((p) => p !== plan) : plans.filter((p) => cur.includes(p) || p === plan) });
  };

  const save = async () => {
    setSaving(true);
    setMsg({ type: "", text: "" });
    try {
      const d = await saveModuleConfig(config);
      setConfig(d.modules);
      setOriginal(JSON.stringify(d.modules));
      setMsg({ type: "success", text: "Module settings saved. Customers see the change straight away." });
    } catch (e) {
      setMsg({ type: "danger", text: e.message });
    } finally {
      setSaving(false);
    }
  };

  if (!config) return msg.text ? <div className={`alert alert-${msg.type}`}>{msg.text}</div> : <Loading label="Loading modules..." />;

  return (
    <div className="fade-in">
      {msg.text && <div className={`alert alert-${msg.type}`}>{msg.text}</div>}

      <section className="content-panel mb-4">
        <div className="panel-heading flex-wrap gap-2">
          <div>
            <h5><Wrench size={16} className="me-1 text-primary" />Audit &amp; fix a website</h5>
            <p>Pick any customer website to run the modules on it, see every failing check and get fixes.</p>
          </div>
          <div className="d-flex gap-2 flex-wrap">
            <select className="form-select form-select-sm" style={{ width: "auto", minWidth: 280 }} value={site}
              aria-label="Website" onChange={(e) => setSite(e.target.value)}>
              <option value="">{websites.length ? "Choose a website…" : "No websites yet"}</option>
              {websites.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.website_url} · {w.owner_email || w.website_owner}
                </option>
              ))}
            </select>
            <button type="button" className="btn btn-sm btn-primary" disabled={!site}
              onClick={() => navigate(`/admin/websites/${site}/modules`)}>
              Open modules
            </button>
          </div>
        </div>
      </section>

      <section className="content-panel mb-4">
        <div className="panel-heading flex-wrap gap-2">
          <div>
            <h5>Module access</h5>
            <p>Switch a module off for everyone, or choose which plans can audit it. Locked modules show customers an upgrade prompt.</p>
          </div>
          <button type="button" className="btn btn-sm btn-primary" disabled={!dirty || saving} onClick={save}>
            <Save size={14} /> {saving ? "Saving..." : "Save changes"}
          </button>
        </div>
        <div className="table-responsive">
          <table className="table align-middle mb-0">
            <thead>
              <tr>
                <th>No.</th>
                <th>Module</th>
                <th>Enabled</th>
                {plans.map((p) => <th key={p} className="text-center">{PLAN_LABELS?.[p] || p}</th>)}
              </tr>
            </thead>
            <tbody>
              {OPTIMIZATION_MODULES.map((m) => {
                const c = config[m.id];
                const Icon = m.icon;
                return (
                  <tr key={m.id} className={c.enabled ? "" : "text-muted"}>
                    <td>{m.no}</td>
                    <td>
                      <div className="d-flex align-items-center gap-2">
                        <span className="module-card-icon"><Icon size={16} /></span>
                        <div>
                          <strong className="d-block">{m.short}</strong>
                          <small className="text-muted">{m.name}</small>
                        </div>
                      </div>
                    </td>
                    <td>
                      <div className="form-check form-switch m-0">
                        <input className="form-check-input" type="checkbox" role="switch" checked={c.enabled}
                          aria-label={`${m.short} enabled`} onChange={(e) => update(m.id, { enabled: e.target.checked })} />
                      </div>
                    </td>
                    {plans.map((p) => (
                      <td key={p} className="text-center">
                        <input className="form-check-input" type="checkbox" disabled={!c.enabled}
                          aria-label={`${m.short} on ${p}`} checked={c.plans.includes(p)} onChange={() => togglePlan(m.id, p)} />
                      </td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      <section className="content-panel">
        <div className="panel-heading flex-wrap gap-2">
          <div>
            <h5>How customers score</h5>
            <p>
              Latest audit per website in the last {days} days
              {stats ? ` · ${stats.websites_with_modules} website(s) audited with modules` : ""}. Click a row for the weakest sites and most common failures.
            </p>
          </div>
          <div className="btn-group btn-group-sm">
            {PERIODS.map((d) => (
              <button key={d} type="button" className={`btn ${days === d ? "btn-primary" : "btn-outline-secondary"}`} onClick={() => setDays(d)}>
                {d === 365 ? "1 year" : `${d} days`}
              </button>
            ))}
          </div>
        </div>
        {!stats ? (
          <Loading label="Loading module stats..." />
        ) : (
          <div className="table-responsive">
            <table className="table align-middle mb-0">
              <thead>
                <tr>
                  <th />
                  <th>Module</th>
                  <th className="text-end">Audit runs</th>
                  <th className="text-end">Websites</th>
                  <th className="text-end">Avg score</th>
                  <th>Grades</th>
                  <th>Most common failure</th>
                </tr>
              </thead>
              <tbody>
                {OPTIMIZATION_MODULES.map((m) => {
                  const s = statsById[m.id] || {};
                  const isOpen = open === m.id;
                  return (
                    <Fragment key={m.id}>
                      <tr role="button" onClick={() => setOpen(isOpen ? "" : m.id)} style={{ cursor: "pointer" }}>
                        <td>{isOpen ? <ChevronDown size={15} /> : <ChevronRight size={15} />}</td>
                        <td><strong>{m.short}</strong>{config[m.id].enabled ? "" : <small className="text-muted"> (off)</small>}</td>
                        <td className="text-end">{s.audit_runs ?? 0}</td>
                        <td className="text-end">{s.websites ?? 0}</td>
                        <td className="text-end fw-bold" style={{ color: scoreTone(s.avg_score) }}>{s.avg_score ?? "—"}</td>
                        <td><small>{Object.entries(s.grades || {}).sort().map(([g, n]) => `${g}:${n}`).join("  ") || "—"}</small></td>
                        <td><small>{s.top_failing?.[0] ? `${s.top_failing[0].title} (${s.top_failing[0].websites})` : "—"}</small></td>
                      </tr>
                      {isOpen && (
                        <tr>
                          <td colSpan={7} className="bg-light">
                            <div className="row g-3 p-2">
                              <div className="col-lg-5">
                                <strong className="d-block mb-2">Most common failures</strong>
                                {s.top_failing?.length ? (
                                  <ul className="mb-0 small">
                                    {s.top_failing.map((f) => <li key={f.title}>{f.title}: {f.websites} website(s)</li>)}
                                  </ul>
                                ) : <small className="text-muted">No failures recorded.</small>}
                              </div>
                              <div className="col-lg-7">
                                <strong className="d-block mb-2">Lowest-scoring websites</strong>
                                {s.lowest_sites?.length ? (
                                  <table className="table table-sm mb-0 small">
                                    <tbody>
                                      {s.lowest_sites.map((w) => (
                                        <tr key={w.website_id}>
                                          <td><Link to={`/admin/websites/${w.website_id}/modules/${m.id}`}>{w.website_url}</Link></td>
                                          <td>{w.owner_email}</td>
                                          <td>{PLAN_LABELS?.[w.plan] || w.plan}</td>
                                          <td className="text-end fw-bold" style={{ color: scoreTone(w.score) }}>{w.score ?? "N/A"}</td>
                                          <td className="text-end">{w.failed} fail</td>
                                        </tr>
                                      ))}
                                    </tbody>
                                  </table>
                                ) : <small className="text-muted">No website has been audited with this module yet.</small>}
                              </div>
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
