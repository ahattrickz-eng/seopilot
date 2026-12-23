import { AlertCircle, CalendarClock, Copy, LayoutDashboard, Link2, Plus, RefreshCw, Trash2, Upload } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import AddSource, { ConnectorIcon } from "../../components/insights/SourceForms";
import Dialog from "../../components/insights/Dialog";
import Loading from "../../components/Loading";
import {
  createDashboard, deleteDashboard, deleteSource, duplicateDashboard, getDashboards, getSources, getTemplates, refreshSource,
} from "../../services/insightsService";
import "../../styles/insights.css";

const when = (value) => (value ? new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "–");

export default function InsightsHome() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "sources" ? "sources" : "dashboards";
  const [dashboards, setDashboards] = useState(null);
  const [sources, setSources] = useState([]);
  const [templates, setTemplates] = useState([]);
  const [dialog, setDialog] = useState("");
  const [doomed, setDoomed] = useState(null); // what the "Delete?" question is about
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    const [d, s, t] = await Promise.all([getDashboards(), getSources(), getTemplates()]);
    setDashboards(d);
    setSources(s);
    setTemplates(t);
  }, []);
  useEffect(() => { load().catch((e) => { setError(e.message); setDashboards([]); }); }, [load]);

  const run = async (key, work) => {
    setBusy(key);
    setError("");
    try { await work(); } catch (e) { setError(e.message); } finally { setBusy(""); }
  };
  const create = (body) => run("create", async () => {
    const made = await createDashboard(body);
    navigate(`/insights/dashboards/${made.id}${body.template ? "" : "?edit=1"}`);
  });
  const importDesign = (file) => run("create", async () => {
    let design;
    try { design = JSON.parse(await file.text()); } catch { throw new Error("This is not a dashboard design file"); }
    if (!Array.isArray(design?.pages)) throw new Error("This is not a dashboard design file");
    const made = await createDashboard({ name: String(design.name || "Imported dashboard").slice(0, 120), pages: design.pages });
    navigate(`/insights/dashboards/${made.id}?edit=1`);
  });
  const remove = () => run("delete", async () => {
    const { kind, id } = doomed;
    setDoomed(null);
    await (kind === "source" ? deleteSource(id) : deleteDashboard(id));
    await load();
  });

  if (!dashboards) return <Loading label="Loading Insights Studio..." />;
  return (
    <div className="fade-in ins-home">
      <div className="page-heading">
        <div>
          <span className="eyebrow">INSIGHTS STUDIO</span>
          <h2>Dashboards from all your data</h2>
          <p>Connect data sources, build interactive dashboards, and share or email them.</p>
        </div>
        {tab === "dashboards"
          ? <button type="button" className="btn btn-primary" onClick={() => setDialog("new")}><Plus size={16} /> New dashboard</button>
          : <button type="button" className="btn btn-primary" onClick={() => setDialog("source")}><Plus size={16} /> Add data source</button>}
      </div>
      {error && <div className="alert alert-danger" role="alert">{error}</div>}

      <div className="ins-tabs" role="tablist">
        {[["dashboards", `Dashboards (${dashboards.length})`], ["sources", `Data sources (${sources.length})`]].map(([id, text]) => (
          <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setParams(id === "sources" ? { tab: id } : {})}>{text}</button>
        ))}
      </div>

      {tab === "dashboards" && (dashboards.length ? (
        <div className="ins-cards">
          {dashboards.map((d) => (
            <article key={d.id}>
              <Link to={`/insights/dashboards/${d.id}`}><LayoutDashboard size={18} aria-hidden="true" /><strong>{d.name}</strong></Link>
              <p>{d.charts} {d.charts === 1 ? "item" : "items"} on {d.pages} {d.pages === 1 ? "page" : "pages"}</p>
              <p>Changed {when(d.updated_at)}</p>
              <footer>
                {d.shared && <span className="ins-badge"><Link2 size={12} /> Shared</span>}
                {d.scheduled && <span className="ins-badge"><CalendarClock size={12} /> Emailed</span>}
                <button type="button" className="ins-icon ms-auto" title="Copy" aria-label={`Copy ${d.name}`} disabled={Boolean(busy)} onClick={() => run("copy", async () => { await duplicateDashboard(d.id); await load(); })}><Copy size={15} /></button>
                <button type="button" className="ins-icon" title="Delete" aria-label={`Delete ${d.name}`} onClick={() => setDoomed({ kind: "dashboard", id: d.id, name: d.name })}><Trash2 size={15} /></button>
              </footer>
            </article>
          ))}
        </div>
      ) : (
        <div className="content-panel ins-start">
          <h5>Start with a ready-made dashboard</h5>
          <p>These use your own SEO audits. You can change everything later.</p>
          <div className="ins-connectors">
            {templates.map((t) => <button type="button" key={t.id} disabled={Boolean(busy)} onClick={() => create({ template: t.id })}><LayoutDashboard size={20} aria-hidden="true" /><strong>{t.name}</strong><span>{t.description}</span></button>)}
          </div>
        </div>
      ))}

      {tab === "sources" && (sources.length ? (
        <div className="content-panel table-responsive">
          <table className="table align-middle mb-0">
            <thead><tr><th>Name</th><th>Type</th><th className="text-end">Rows</th><th>Updated</th><th><span className="visually-hidden">Actions</span></th></tr></thead>
            <tbody>{sources.map((s) => (
              <tr key={s.id}>
                <td><Link className="ins-source-link" to={`/insights/sources/${s.id}`}><ConnectorIcon id={s.connector} size={16} /> {s.name}</Link>
                  {s.last_error && <small className="text-danger d-block"><AlertCircle size={12} /> {s.last_error}</small>}</td>
                <td>{s.connector_name}</td>
                <td className="text-end">{s.live ? "–" : s.row_count.toLocaleString()}</td>
                <td>{s.live ? "Always up to date" : when(s.refreshed_at)}</td>
                <td className="text-end text-nowrap">
                  {!s.live && s.connector !== "file" && <button type="button" className="ins-icon" title="Update now" aria-label={`Update ${s.name} now`} disabled={Boolean(busy)} onClick={() => run(s.id, async () => { try { await refreshSource(s.id); } finally { await load(); } })}><RefreshCw size={15} className={busy === s.id ? "ins-spin" : ""} /></button>}
                  <button type="button" className="ins-icon" title="Delete" aria-label={`Delete ${s.name}`} onClick={() => setDoomed({ kind: "source", id: s.id, name: s.name })}><Trash2 size={15} /></button>
                </td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      ) : (
        <div className="content-panel ins-start"><h5>No data sources yet</h5><p>Add a file, a Google Sheet, a database, a web API or your SEO data.</p><button type="button" className="btn btn-primary" onClick={() => setDialog("source")}><Plus size={16} /> Add data source</button></div>
      ))}

      {dialog === "new" && (
        <Dialog title="New dashboard" wide onClose={() => setDialog("")}>
          {error && <div className="alert alert-danger">{error}</div>}
          <div className="ins-connectors">
            <button type="button" disabled={Boolean(busy)} onClick={() => create({ name: "Untitled dashboard" })}><Plus size={20} aria-hidden="true" /><strong>Empty dashboard</strong><span>Start from nothing.</span></button>
            {templates.map((t) => <button type="button" key={t.id} disabled={Boolean(busy)} onClick={() => create({ template: t.id })}><LayoutDashboard size={20} aria-hidden="true" /><strong>{t.name}</strong><span>{t.description}</span></button>)}
            <label className="ins-upload"><Upload size={20} aria-hidden="true" /><strong>Design file</strong><span>Open a design that was saved from a dashboard.</span><input type="file" accept=".json" className="visually-hidden" onChange={(e) => { if (e.target.files[0]) importDesign(e.target.files[0]); e.target.value = ""; }} /></label>
          </div>
        </Dialog>
      )}
      {dialog === "source" && <AddSource sources={sources} onClose={() => setDialog("")} onAdded={(s) => navigate(`/insights/sources/${s.id}`)} />}
      {doomed && (
        <Dialog title={`Delete ${doomed.name}?`} onClose={() => setDoomed(null)} footer={<><button type="button" className="btn btn-outline-secondary" onClick={() => setDoomed(null)}>Keep it</button><button type="button" className="btn btn-danger" onClick={remove}>Delete</button></>}>
          <p className="mb-0">{doomed.kind === "source" ? "The imported data is deleted too." : "Its share link and scheduled emails stop working. Your data sources stay."} This cannot be undone.</p>
        </Dialog>
      )}
    </div>
  );
}
