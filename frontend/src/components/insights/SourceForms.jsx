import { ArrowLeft, BarChart3, Combine, Database, FileSpreadsheet, Globe, LineChart, Megaphone, Plus, Search, Sheet, Tags, X } from "lucide-react";
import { useEffect, useState } from "react";

import { createSource, getConnectors, testSource, uploadSource } from "../../services/insightsService";
import Dialog from "./Dialog";
import GoogleFields from "./GoogleFields";
import { AGGS, format, GRAINS } from "./model";

const ICONS = { seo_data: BarChart3, file: FileSpreadsheet, web: Globe, google_sheet: Sheet, search_console: Search, ga4: LineChart, google_ads: Megaphone, tag_manager: Tags, mysql: Database, blend: Combine };
export const ConnectorIcon = ({ id, size = 18 }) => { const Icon = ICONS[id] || Database; return <Icon size={size} aria-hidden="true" />; };

export const REFRESH = [[0, "Only when I ask"], [1, "Every hour"], [6, "Every 6 hours"], [12, "Every 12 hours"], [24, "Every day"], [168, "Every week"]];

export function Preview({ data }) {
  if (!data?.columns.length) return null;
  return (
    <div className="ins-table ins-preview" tabIndex={0} role="region" aria-label="First rows of the data">
      <table>
        <thead><tr>{data.columns.map((c) => <th key={c.id} scope="col" className={c.type === "number" ? "num" : ""}>{c.name}</th>)}</tr></thead>
        <tbody>{data.rows.map((r, i) => <tr key={i}>{r.map((v, n) => <td key={n} className={data.columns[n].type === "number" ? "num" : ""}>{format(v, data.columns[n])}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

/** The form a connector describes on the server. A new connector needs no screen of its own. */
export function ConfigForm({ connector, value, onChange, saved = [] }) {
  if (!connector.scope) return <Inputs fields={connector.fields} {...{ value, onChange, saved }} />;
  return (
    <GoogleFields key={connector.id} connector={connector} fields={connector.fields} {...{ value, onChange, saved }}>
      {(fields) => <Inputs fields={fields} {...{ value, onChange, saved }} />}
    </GoogleFields>
  );
}

function Inputs({ fields, value, onChange, saved }) {
  return fields.map((f) => {
    const common = {
      className: f.type === "select" ? "form-select" : "form-control", value: value[f.key] ?? f.default ?? "",
      onChange: (e) => onChange({ ...value, [f.key]: e.target.value }), required: f.required && !saved.includes(f.key),
      placeholder: saved.includes(f.key) ? "Saved. Leave empty to keep it" : undefined, autoComplete: "off", spellCheck: false,
    };
    return (
      <label className="ins-row" key={f.key}>
        <span>{f.label}{!f.required && <em> (optional)</em>}</span>
        {f.type === "select" ? <select {...common}>{f.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>
          : f.type === "textarea" ? <textarea {...common} rows={4} />
            : <input {...common} type={f.type === "password" ? "password" : f.type === "number" ? "number" : "text"} autoComplete={f.type === "password" ? "new-password" : "off"} />}
        {f.help && <small>{f.help}</small>}
      </label>
    );
  });
}

const blankTable = () => ({ source_id: "", keys: [{ field: "", grain: null }], dimensions: [], metrics: [] });

export function BlendForm({ sources, value, onChange }) {
  const usable = sources.filter((s) => s.connector !== "blend");
  const tables = value.tables || [blankTable(), blankTable()];
  const set = (list) => onChange({ join: value.join || "left", tables: list });
  const change = (i, part) => set(tables.map((t, n) => (n === i ? { ...t, ...part } : t)));
  const pick = (i, id) => {
    const fields = usable.find((s) => s.id === id)?.fields.filter((f) => !f.hidden) || [];
    const date = fields.find((f) => f.type === "date");
    const key = date || fields.find((f) => f.type === "text") || fields[0];
    const numbers = fields.filter((f) => f.type === "number").slice(0, 3);
    change(i, { source_id: id, keys: tables[0].keys.map((_, n) => (n === 0 && key ? { field: key.id, grain: key.type === "date" ? "day" : null } : { field: "", grain: null })),
      dimensions: [], metrics: numbers.map((f) => ({ field: f.id, agg: f.formula ? null : f.agg })) });
  };
  if (usable.length < 2) return <p className="ins-note">A blend joins two data sources. Add a second one first.</p>;
  return (
    <div className="ins-blend">
      <label className="ins-row"><span>Keep</span>
        <select className="form-select" value={value.join || "left"} onChange={(e) => onChange({ tables, join: e.target.value })}>
          <option value="left">Every row of the first source, with matches from the others</option>
          <option value="inner">Only rows found in all sources</option>
          <option value="full">Every row of every source</option>
        </select>
      </label>
      {tables.map((t, i) => {
        const fields = (usable.find((s) => s.id === t.source_id)?.fields || []).filter((f) => !f.hidden);
        const options = fields.map((f) => <option key={f.id} value={f.id}>{f.name}</option>);
        return (
          <fieldset key={i}><legend>Source {i + 1}</legend>
            <div className="ins-field">
              <select className="form-select form-select-sm" aria-label={`Source ${i + 1}`} value={t.source_id} onChange={(e) => pick(i, e.target.value)}>
                <option value="">Choose</option>{usable.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
              {tables.length > 2 && <button type="button" className="ins-icon" aria-label={`Remove source ${i + 1}`} onClick={() => set(tables.filter((_, n) => n !== i))}><X size={14} /></button>}
            </div>
            {t.source_id && (
              <>
                <span className="ins-mini">Join on</span>
                {t.keys.map((k, n) => {
                  const isDate = fields.find((f) => f.id === k.field)?.type === "date";
                  const put = (part) => change(i, { keys: t.keys.map((x, m) => (m === n ? { ...x, ...part } : x)) });
                  return (
                    <div className="ins-field" key={n}>
                      <select className="form-select form-select-sm" aria-label={`Source ${i + 1}: join field ${n + 1}`} value={k.field} onChange={(e) => put({ field: e.target.value, grain: fields.find((f) => f.id === e.target.value)?.type === "date" ? "day" : null })}><option value="">Choose</option>{options}</select>
                      {isDate && <select className="form-select form-select-sm" aria-label="Group dates by" value={k.grain || "day"} onChange={(e) => put({ grain: e.target.value })}>{GRAINS.map(([g, text]) => <option key={g} value={g}>{text}</option>)}</select>}
                    </div>
                  );
                })}
                <span className="ins-mini">Bring in</span>
                <div className="ins-choices">
                  {fields.filter((f) => !t.keys.some((k) => k.field === f.id)).map((f) => {
                    const metric = t.metrics.find((m) => m.field === f.id);
                    const on = metric || t.dimensions.includes(f.id);
                    const toggle = () => (f.type === "number"
                      ? change(i, { metrics: metric ? t.metrics.filter((m) => m !== metric) : [...t.metrics, { field: f.id, agg: f.formula ? null : f.agg }] })
                      : change(i, { dimensions: on ? t.dimensions.filter((d) => d !== f.id) : [...t.dimensions, f.id] }));
                    return (
                      <span key={f.id}><label><input type="checkbox" checked={Boolean(on)} onChange={toggle} /> {f.name}</label>
                        {metric && !f.formula && <select aria-label={`${f.name}: total`} value={metric.agg} onChange={(e) => change(i, { metrics: t.metrics.map((m) => (m === metric ? { ...m, agg: e.target.value } : m)) })}>{AGGS.map(([a, text]) => <option key={a} value={a}>{text}</option>)}</select>}
                      </span>
                    );
                  })}
                </div>
              </>
            )}
          </fieldset>
        );
      })}
      <div className="d-flex gap-2 flex-wrap">
        {tables.length < 5 && <button type="button" className="ins-add" onClick={() => set([...tables, { ...blankTable(), keys: tables[0].keys.map(() => ({ field: "", grain: null })) }])}><Plus size={13} /> Add a source</button>}
        {tables[0].keys.length < 4 && <button type="button" className="ins-add" onClick={() => set(tables.map((t) => ({ ...t, keys: [...t.keys, { field: "", grain: null }] })))}><Plus size={13} /> Join on one more field</button>}
        {tables[0].keys.length > 1 && <button type="button" className="ins-add" onClick={() => set(tables.map((t) => ({ ...t, keys: t.keys.slice(0, -1) })))}><X size={13} /> Remove the last join field</button>}
      </div>
    </div>
  );
}

/** Choose a connector, fill it in, look at the data, save. */
export default function AddSource({ sources, onClose, onAdded }) {
  const [connectors, setConnectors] = useState([]);
  const [chosen, setChosen] = useState(null);
  const [config, setConfig] = useState({});
  const [name, setName] = useState("");
  const [file, setFile] = useState(null);
  const [refresh, setRefresh] = useState(24);
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  useEffect(() => { getConnectors().then(setConnectors).catch((e) => setError(e.message)); }, []);

  const body = () => ({ connector: chosen.id, config: Object.fromEntries([...chosen.fields.map((f) => [f.key, f.default]), ...Object.entries(config)]), name, refresh_hours: chosen.live ? 0 : refresh });
  const run = async (kind, work) => {
    setBusy(kind);
    setError("");
    try { await work(); } catch (e) { setError(e.message); } finally { setBusy(""); }
  };
  const save = (event) => {
    event.preventDefault();
    run("save", async () => onAdded(chosen.id === "file" ? await uploadSource(file, { name, option: config.option }) : await createSource(body())));
  };
  const look = () => run("test", async () => setPreview(await testSource(body())));
  const choose = (c) => { setChosen(c); setConfig({}); setPreview(null); setError(""); setName(c && !["file"].includes(c.id) ? c.name : ""); };

  const groups = [["Google", connectors.filter((c) => c.category === "Google")], ["Other sources", connectors.filter((c) => c.category !== "Google")]].filter(([, list]) => list.length);
  if (!chosen) {
    return (
      <Dialog title="Add a data source" wide onClose={onClose}>
        {error && <div className="alert alert-danger">{error}</div>}
        {groups.map(([group, list]) => (
          <section key={group} className="ins-group"><h4>{group}</h4>
            <div className="ins-connectors">
              {list.map((c) => (
                <button type="button" key={c.id} onClick={() => choose(c)}><ConnectorIcon id={c.id} size={20} /><strong>{c.name}</strong><span>{c.description}</span></button>
              ))}
            </div>
          </section>
        ))}
      </Dialog>
    );
  }
  const isFile = chosen.id === "file";
  const isBlend = chosen.id === "blend";
  const ready = isFile ? file : chosen.scope ? (config.account || config.key) && config[chosen.fields.find((f) => f.lookup).key] : !isBlend || config.tables?.every((t) => t.source_id && t.keys.every((k) => k.field));
  return (
    <Dialog title={chosen.name} wide onClose={onClose} footer={(
      <>
        <button type="button" className="btn btn-outline-secondary me-auto" onClick={() => choose(null)}><ArrowLeft size={15} /> Back</button>
        {!isFile && <button type="button" className="btn btn-outline-primary" disabled={Boolean(busy) || !ready} onClick={look}>{busy === "test" ? "Connecting…" : "Preview the data"}</button>}
        <button type="submit" form="ins-source" className="btn btn-primary" disabled={Boolean(busy) || !ready}>{busy === "save" ? "Adding…" : "Add data source"}</button>
      </>
    )}>
      <form id="ins-source" onSubmit={save}>
        <p className="text-muted">{chosen.description}</p>
        {error && <div className="alert alert-danger" role="alert">{error}</div>}
        {isFile && (
          <>
            <label className="ins-row"><span>File</span><input type="file" className="form-control" accept=".csv,.tsv,.json,.xlsx" required onChange={(e) => { setFile(e.target.files[0] || null); setName((e.target.files[0]?.name || "").replace(/\.[^.]+$/, "")); }} /></label>
            {file && /\.(xlsx|json)$/i.test(file.name) && <label className="ins-row"><span>{/xlsx$/i.test(file.name) ? "Sheet name" : "Where the list is, for example data.items"}<em> (optional)</em></span><input className="form-control" value={config.option || ""} onChange={(e) => setConfig({ option: e.target.value })} /></label>}
          </>
        )}
        <label className="ins-row"><span>Name</span><input className="form-control" value={name} maxLength={120} required onChange={(e) => setName(e.target.value)} /></label>
        {isBlend ? <BlendForm sources={sources} value={config} onChange={setConfig} /> : <ConfigForm connector={chosen} value={config} onChange={setConfig} />}
        {!isFile && !chosen.live && <label className="ins-row"><span>Update the data</span><select className="form-select" value={refresh} onChange={(e) => setRefresh(Number(e.target.value))}>{REFRESH.map(([h, text]) => <option key={h} value={h}>{text}</option>)}</select></label>}
      </form>
      {preview && <><p className="mt-3 mb-2"><strong>{preview.row_count.toLocaleString()} rows</strong>{preview.truncated && " (the limit was reached, the rest is left out)"}</p><Preview data={preview} /></>}
    </Dialog>
  );
}
