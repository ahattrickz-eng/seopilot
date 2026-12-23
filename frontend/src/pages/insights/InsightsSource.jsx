import { ArrowLeft, LayoutDashboard, Plus, RefreshCw, Sigma, Trash2, Upload } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import Dialog from "../../components/insights/Dialog";
import { AGGS, format, TYPE_LABELS, uid } from "../../components/insights/model";
import { BlendForm, ConfigForm, Preview, REFRESH } from "../../components/insights/SourceForms";
import Loading from "../../components/Loading";
import { checkFormula, createStarter, getConnectors, getSource, getSources, refreshSource, saveFields, updateSource, uploadSource } from "../../services/insightsService";
import "../../styles/insights.css";

const FUNCTIONS = "SUM AVG MIN MAX COUNT COUNT_DISTINCT MEDIAN · IF CASE AND OR NOT · ROUND ABS CEIL FLOOR SQRT LOG10 · CONCAT UPPER LOWER TRIM LENGTH REPLACE SUBSTR CONTAINS STARTS_WITH COALESCE · YEAR MONTH DAY DATE_DIFF";

function FormulaDialog({ sourceId, fields, field, onClose, onSave }) {
  const [name, setName] = useState(field?.name || "");
  const [formula, setFormula] = useState(field?.formula || "");
  const [look, setLook] = useState(field?.format || "");
  const [check, setCheck] = useState(null);
  useEffect(() => {
    if (!formula.trim()) { setCheck(null); return undefined; }
    let alive = true;
    const timer = setTimeout(() => checkFormula(sourceId, formula)
      .then((r) => alive && setCheck(r)).catch((e) => alive && setCheck({ error: e.message })), 400);
    return () => { alive = false; clearTimeout(timer); };
  }, [formula, sourceId]);
  const others = fields.filter((f) => f.id !== field?.id);
  const taken = others.some((f) => f.name.toLowerCase() === name.trim().toLowerCase());
  const save = () => onSave({ id: field?.id || `calc_${uid()}`, name: name.trim(), formula, format: look, type: check.type, agg: check.type === "number" ? "sum" : "count", hidden: false, ...(field && { hidden: field.hidden, agg: field.agg }) });
  return (
    <Dialog title={field ? "Change the calculated field" : "New calculated field"} wide onClose={onClose}
      footer={<button type="button" className="btn btn-primary" disabled={!name.trim() || taken || !check || Boolean(check.error)} onClick={save}>Use this field</button>}>
      <label className="ins-row"><span>Name</span><input className="form-control" value={name} maxLength={100} onChange={(e) => setName(e.target.value)} />{taken && <small className="text-danger">Another field has this name</small>}</label>
      <label className="ins-row"><span>Formula</span><textarea className="form-control font-monospace" rows={4} maxLength={1000} spellCheck={false} value={formula} placeholder="SUM(Clicks) / SUM(Impressions)" onChange={(e) => setFormula(e.target.value)} /></label>
      <div aria-live="polite">{check?.error ? <p className="text-danger">{check.error}</p>
        : check && <p className="text-success">Works. {check.aggregate ? "Total" : "First rows"}: {check.example.map((v) => format(v, { type: check.type, format: look })).join(", ")}</p>}</div>
      <label className="ins-row"><span>Show as</span><select className="form-select" value={look} onChange={(e) => setLook(e.target.value)}><option value="">Plain</option><option value="percent">Percent</option><option value="currency">Currency ($)</option><option value="duration">Minutes and seconds</option></select></label>
      <span className="ins-mini">Click a field to add it</span>
      <div className="ins-tokens">{others.map((f) => <button type="button" key={f.id} onClick={() => setFormula(`${formula}${formula && !/[\s(]$/.test(formula) ? " " : ""}[${f.name}]`)}>{f.name}</button>)}</div>
      <p className="text-muted small mt-3 mb-0">{FUNCTIONS}</p>
    </Dialog>
  );
}

function SettingsDialog({ source, onClose, onSaved }) {
  const [connector, setConnector] = useState(null);
  const [sources, setSources] = useState([]);
  const [config, setConfig] = useState(source.config);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    Promise.all([getConnectors(), getSources()]).then(([c, s]) => { setConnector(c.find((x) => x.id === source.connector)); setSources(s); }).catch((e) => setError(e.message));
  }, [source.connector]);
  const save = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try { await updateSource(source.id, { config }); onSaved(); } catch (e) { setError(e.message); setBusy(false); }
  };
  return (
    <Dialog title="Connection" wide onClose={onClose} footer={<button type="submit" form="ins-config" className="btn btn-primary" disabled={busy || !connector}>{busy ? "Connecting…" : "Save and load the data"}</button>}>
      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      <form id="ins-config" onSubmit={save}>
        {connector && (source.connector === "blend" ? <BlendForm sources={sources} value={config} onChange={setConfig} /> : <ConfigForm connector={connector} value={config} saved={source.saved_secrets} onChange={setConfig} />)}
      </form>
    </Dialog>
  );
}

export default function InsightsSource() {
  const { sourceId } = useParams();
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [fields, setFields] = useState([]);
  const [name, setName] = useState("");
  const [dialog, setDialog] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [note, setNote] = useState("");

  const load = useCallback(async () => {
    const next = await getSource(sourceId);
    setData(next);
    setFields(next.source.fields);
    setName(next.source.name);
  }, [sourceId]);
  useEffect(() => { load().catch((e) => setError(e.message)); }, [load]);

  const run = async (key, work, done) => {
    setBusy(key);
    setError("");
    setNote("");
    try { await work(); await load(); setNote(done); } catch (e) { setError(e.message); } finally { setBusy(""); }
  };
  if (!data) return error ? <div className="alert alert-danger">{error} <Link to="/insights?tab=sources">Back to the data sources</Link></div> : <Loading label="Loading the data source..." />;

  const { source } = data;
  const changed = JSON.stringify(fields) !== JSON.stringify(source.fields);
  const set = (id, change) => setFields(fields.map((f) => (f.id === id ? { ...f, ...change } : f)));
  return (
    <div className="fade-in">
      <Link to="/insights?tab=sources" className="ins-back"><ArrowLeft size={15} /> Data sources</Link>
      <div className="page-heading">
        <div>
          <span className="eyebrow">{source.connector_name}</span>
          <input className="ins-title" aria-label="Name of the data source" value={name} maxLength={120} onChange={(e) => setName(e.target.value)}
            onBlur={() => (name.trim() && name.trim() !== source.name ? run("name", () => updateSource(sourceId, { name: name.trim() }), "Name saved") : setName(source.name))} />
          <p>{source.live ? "Always up to date" : `${source.row_count.toLocaleString()} rows, updated ${new Date(source.refreshed_at).toLocaleString()}`}{source.truncated && ". The limit was reached, so some rows are left out"}{data.used_by.length > 0 && `. Used by ${data.used_by.join(", ")}`}</p>
        </div>
        <div className="d-flex gap-2 flex-wrap">
          <button type="button" className="btn btn-primary" disabled={Boolean(busy)} onClick={async () => {
            setBusy("starter");
            try { navigate(`/insights/dashboards/${(await createStarter(sourceId)).id}`); } catch (e) { setError(e.message); setBusy(""); }
          }}><LayoutDashboard size={15} /> {busy === "starter" ? "Creating…" : "Create a dashboard"}</button>
          {source.connector === "file"
            ? <label className="btn btn-outline-secondary mb-0"><Upload size={15} /> {busy === "file" ? "Uploading…" : "Replace the file"}<input type="file" className="visually-hidden" accept=".csv,.tsv,.json,.xlsx" disabled={Boolean(busy)} onChange={(e) => { const file = e.target.files[0]; e.target.value = ""; if (file) run("file", () => uploadSource(file, { replace: sourceId, option: source.config.option }), "New data loaded"); }} /></label>
            : <button type="button" className="btn btn-outline-secondary" onClick={() => setDialog({ kind: "settings" })}>Connection</button>}
          {!source.live && source.connector !== "file" && (
            <>
              <select className="form-select w-auto" aria-label="Update the data" value={source.refresh_hours} disabled={Boolean(busy)} onChange={(e) => run("hours", () => updateSource(sourceId, { refresh_hours: Number(e.target.value) }), "Saved")}>{REFRESH.map(([h, text]) => <option key={h} value={h}>{text}</option>)}</select>
              <button type="button" className="btn btn-outline-secondary" disabled={Boolean(busy)} onClick={() => run("refresh", () => refreshSource(sourceId), "Data updated")}><RefreshCw size={15} className={busy === "refresh" ? "ins-spin" : ""} /> Update now</button>
            </>
          )}
        </div>
      </div>
      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      {data.preview_error && <div className="alert alert-danger">{data.preview_error}</div>}
      {source.last_error && <div className="alert alert-warning">The last update failed, so you see the data from before: {source.last_error}</div>}
      {note && <div className="alert alert-success" role="status">{note}</div>}

      <section className="content-panel mb-4">
        <div className="panel-heading">
          <div><h5>Fields</h5><p>Rename fields, correct their type, or add your own with a formula.</p></div>
          <div className="d-flex gap-2">
            <button type="button" className="btn btn-sm btn-outline-primary" onClick={() => setDialog({ kind: "formula" })}><Plus size={14} /> Calculated field</button>
            <button type="button" className="btn btn-sm btn-primary" disabled={!changed || Boolean(busy)} onClick={() => run("fields", () => saveFields(sourceId, fields), "Fields saved")}>{busy === "fields" ? "Saving…" : "Save fields"}</button>
          </div>
        </div>
        <div className="table-responsive">
          <table className="table align-middle mb-0 ins-fields">
            <thead><tr><th>Name</th><th>Type</th><th>Usual total</th><th>Show as</th><th>Visible</th><th><span className="visually-hidden">Actions</span></th></tr></thead>
            <tbody>{fields.map((f) => (
              <tr key={f.id}>
                <td><input className="form-control form-control-sm" aria-label={`Name of ${f.name}`} value={f.name} maxLength={100} onChange={(e) => set(f.id, { name: e.target.value })} />{f.formula && <code>{f.formula}</code>}</td>
                <td>{f.formula ? <span><Sigma size={13} /> {TYPE_LABELS[f.type]}</span> : (
                  <div className="d-flex gap-1">
                    <select className="form-select form-select-sm" aria-label={`Type of ${f.name}`} value={f.type} onChange={(e) => set(f.id, { type: e.target.value, agg: e.target.value === "number" ? "sum" : "count" })}>{Object.entries(TYPE_LABELS).map(([k, text]) => <option key={k} value={k}>{text}</option>)}</select>
                    {f.type === "date" && <select className="form-select form-select-sm" aria-label={`Day and month order of ${f.name}`} title="For dates such as 03/04/2026" value={f.date_order || "dmy"} onChange={(e) => set(f.id, { date_order: e.target.value })}><option value="dmy">Day first</option><option value="mdy">Month first</option></select>}
                  </div>
                )}</td>
                <td>{f.agg === "auto" ? "From the formula" : <select className="form-select form-select-sm" aria-label={`Usual total of ${f.name}`} value={f.agg} onChange={(e) => set(f.id, { agg: e.target.value })}>{AGGS.filter(([k]) => f.type === "number" || !["sum", "avg", "median"].includes(k)).map(([k, text]) => <option key={k} value={k}>{text}</option>)}</select>}</td>
                <td>{f.type === "number" && <select className="form-select form-select-sm" aria-label={`Show ${f.name} as`} value={f.format || ""} onChange={(e) => set(f.id, { format: e.target.value })}><option value="">Plain</option><option value="percent">Percent</option><option value="currency">Currency ($)</option><option value="duration">Min and sec</option></select>}</td>
                <td><input type="checkbox" className="form-check-input" aria-label={`Show ${f.name} in the lists`} checked={!f.hidden} onChange={(e) => set(f.id, { hidden: !e.target.checked })} /></td>
                <td className="text-end text-nowrap">{f.formula && <><button type="button" className="btn btn-sm btn-link" onClick={() => setDialog({ kind: "formula", field: f })}>Change</button><button type="button" className="ins-icon" aria-label={`Delete ${f.name}`} onClick={() => setFields(fields.filter((x) => x.id !== f.id))}><Trash2 size={14} /></button></>}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      </section>
      <section className="content-panel"><div className="panel-heading"><div><h5>First rows</h5><p>As the saved fields read them.</p></div></div>{data.preview.rows.length ? <Preview data={data.preview} /> : <p className="ins-note">No rows yet</p>}</section>

      {dialog?.kind === "formula" && <FormulaDialog sourceId={sourceId} fields={source.fields} field={dialog.field} onClose={() => setDialog(null)} onSave={(f) => { setFields(fields.some((x) => x.id === f.id) ? fields.map((x) => (x.id === f.id ? f : x)) : [...fields, f]); setDialog(null); setNote("Field added. Choose Save fields to keep it."); }} />}
      {dialog?.kind === "settings" && <SettingsDialog source={source} onClose={() => setDialog(null)} onSaved={() => { setDialog(null); run("load", async () => {}, "Data loaded"); }} />}
    </div>
  );
}
