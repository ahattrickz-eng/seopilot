import { Plus, X } from "lucide-react";

import { CHARTS } from "./charts";
import { DateChoice } from "./Controls";
import { AGGS, clampBox, FILTER_OPS, GRAINS } from "./model";

function Row({ label, children, hint }) {
  return <label className="ins-row"><span>{label}</span>{children}{hint && <small>{hint}</small>}</label>;
}

const Select = ({ value, onChange, options, empty, name }) => (
  <select className="form-select form-select-sm" aria-label={name} value={value ?? ""} onChange={(e) => onChange(e.target.value || null)}>
    {empty !== undefined && <option value="">{empty}</option>}
    {options.map(([k, text]) => <option key={k} value={k}>{text}</option>)}
  </select>
);

/** A formula with SUM, AVG... is already a total: it has no aggregation and cannot be a dimension. */
const isTotal = (f) => Boolean(f?.formula) && /\b(SUM|AVG|MIN|MAX|COUNT|COUNT_DISTINCT|MEDIAN)\s*\(/i.test(f.formula);

function Dimension({ fields, value, onChange, onRemove, name, empty }) {
  const field = fields.find((f) => f.id === value?.field);
  return (
    <div className="ins-field">
      <Select name={name} value={value?.field} empty={empty} options={fields.filter((f) => !isTotal(f)).map((f) => [f.id, f.name])}
        onChange={(id) => {
          const next = fields.find((f) => f.id === id);
          onChange(id ? { field: id, grain: next?.type === "date" ? "day" : null } : null);
        }} />
      {field?.type === "date" && <Select name={`${name}: group by`} value={value.grain} empty="Exact" options={GRAINS} onChange={(grain) => onChange({ ...value, grain })} />}
      {onRemove && <button type="button" className="ins-icon" aria-label={`Remove ${field?.name || name}`} onClick={onRemove}><X size={14} /></button>}
    </div>
  );
}

function Metric({ fields, value, onChange, onRemove, name }) {
  const field = fields.find((f) => f.id === value.field);
  const numeric = field?.type === "number";
  return (
    <div className="ins-field is-metric">
      <Select name={name} value={value.field} options={[["*", "Record count"], ...fields.map((f) => [f.id, f.name])]}
        onChange={(id) => {
          const next = fields.find((f) => f.id === id);
          onChange({ ...value, field: id, agg: !next || isTotal(next) ? null : next.agg === "auto" ? "sum" : next.agg });
        }} />
      {onRemove && <button type="button" className="ins-icon" aria-label={`Remove ${field?.name || "Record count"}`} onClick={onRemove}><X size={14} /></button>}
      {field && !isTotal(field) && (
        <Select name={`${name}: total`} value={value.agg || field.agg} onChange={(agg) => onChange({ ...value, agg })}
          options={numeric ? AGGS : AGGS.filter(([k]) => ["count", "count_distinct", "min", "max"].includes(k))} />
      )}
      <Select name={`${name}: show as`} value={value.calc} empty="As it is" options={[["percent", "% of total"], ["running", "Running total"]]} onChange={(calc) => onChange({ ...value, calc: calc || "" })} />
      <input className="form-control form-control-sm" aria-label={`${name}: own name`} placeholder="Own name" maxLength={80} value={value.label || ""} onChange={(e) => onChange({ ...value, label: e.target.value || null })} />
    </div>
  );
}

function Filters({ fields, value, onChange }) {
  const set = (i, change) => onChange(value.map((f, n) => (n === i ? { ...f, ...change } : f)));
  return (
    <>
      {value.map((f, i) => {
        const type = fields.find((x) => x.id === f.field)?.type;
        return (
          <div className="ins-field is-filter" key={i}>
            <Select name={`Filter ${i + 1}: field`} value={f.field} options={fields.filter((x) => !isTotal(x)).map((x) => [x.id, x.name])} onChange={(field) => set(i, { field })} />
            <button type="button" className="ins-icon" aria-label={`Remove filter ${i + 1}`} onClick={() => onChange(value.filter((_, n) => n !== i))}><X size={14} /></button>
            <Select name={`Filter ${i + 1}: condition`} value={f.op} options={FILTER_OPS} onChange={(op) => set(i, { op })} />
            {!["is_null", "not_null"].includes(f.op) && (type === "boolean"
              ? <Select name={`Filter ${i + 1}: value`} value={String(f.value ?? "")} empty="Choose" options={[["true", "Yes"], ["false", "No"]]} onChange={(v) => set(i, { value: v })} />
              : <input className="form-control form-control-sm" type={type === "date" ? "date" : "text"} aria-label={`Filter ${i + 1}: value`} value={f.value ?? ""} onChange={(e) => set(i, { value: e.target.value })} />)}
          </div>
        );
      })}
      <button type="button" className="ins-add" disabled={!fields.length || value.length >= 12} onClick={() => onChange([...value, { field: fields.find((f) => !isTotal(f)).id, op: "eq", value: "" }])}><Plus size={13} /> Add a filter</button>
    </>
  );
}

export default function Panel({ widget, sources, onChange, onClose }) {
  const set = (change) => onChange({ ...widget, ...change });
  const chart = CHARTS[widget.type];
  const uses = chart?.uses || {};
  const source = sources.find((s) => s.id === widget.source_id);
  const fields = (source?.fields || []).filter((f) => !f.hidden);
  const dates = fields.filter((f) => f.type === "date" && !isTotal(f));
  const control = widget.type.startsWith("ctl_");
  const dimensions = widget.dimensions || [];
  const metrics = widget.metrics || [];
  const swap = (list, i, value) => (value ? list.map((x, n) => (n === i ? value : x)) : list.filter((_, n) => n !== i));
  const sortable = [...dimensions.slice(0, uses.dimensions).map((d, i) => [`d${i}`, fields.find((f) => f.id === d.field)?.name]),
    ...metrics.slice(0, uses.metrics).map((m, i) => [`m${i}`, m.label || fields.find((f) => f.id === m.field)?.name || "Record count"])].filter(([, n]) => n);

  const changeSource = (id) => {
    const next = sources.find((s) => s.id === id);
    const known = new Set(next?.fields.map((f) => f.id));
    const ok = (x) => x && (x.field === "*" || known.has(x.field));
    const first = (type) => next?.fields.find((f) => f.type === type && !f.formula && !f.hidden)?.id || null;
    set({
      source_id: id,
      dimensions: dimensions.filter(ok).length || !uses.dimensions || !next ? dimensions.filter(ok) : [{ field: first("text") || next.fields[0].id }],
      metrics: metrics.filter(ok).length || !uses.metrics ? metrics.filter(ok) : [{ field: first("number") || "*" }],
      breakdown: ok(widget.breakdown) ? widget.breakdown : null,
      filters: (widget.filters || []).filter(ok),
      date_field: known.has(widget.date_field) ? widget.date_field : first("date"),
      control_field: known.has(widget.control_field) ? widget.control_field : first("text"),
      sort: null,
      default_value: null,
    });
  };
  const changeType = (type) => {
    const next = CHARTS[type].uses;
    let wanted = metrics;
    if (type === "scatter" && metrics.length < 2) wanted = [...metrics, { field: "*" }, { field: "*" }].slice(0, 2);
    set({ type, metrics: wanted, cross_filter: next.cross ? widget.cross_filter : false,
      dimensions: next.dimensions && !dimensions.length && fields.length ? [{ field: (fields.find((f) => f.type === "text") || fields[0]).id }] : dimensions,
      breakdown: type === "pivot" && !widget.breakdown && fields.length ? { field: (fields.find((f) => f.type === "text" && f.id !== dimensions[0]?.field) || fields[0]).id } : widget.breakdown });
  };

  return (
    <aside className="ins-panel" aria-label="Settings">
      <header><h3>{chart ? "Chart settings" : control ? "Filter settings" : "Settings"}</h3><button type="button" className="ins-icon" aria-label="Close the settings" onClick={onClose}><X size={17} /></button></header>

      {chart && (
        <div className="ins-types" role="radiogroup" aria-label="Chart type">
          {Object.entries(CHARTS).map(([id, c]) => (
            <button key={id} type="button" role="radio" aria-checked={widget.type === id} title={c.name} aria-label={c.name} onClick={() => changeType(id)}><c.icon size={17} /></button>
          ))}
        </div>
      )}
      {widget.type !== "divider" && <Row label={widget.type === "image" ? "Description of the image" : "Title"}><input className="form-control form-control-sm" maxLength={120} value={widget.title || ""} onChange={(e) => set({ title: e.target.value })} /></Row>}

      {widget.type === "text" && (
        <>
          <Row label="Text"><textarea className="form-control form-control-sm" rows={6} maxLength={5000} value={widget.text || ""} onChange={(e) => set({ text: e.target.value })} /></Row>
          <Row label="Size"><Select value={widget.size || "normal"} options={[["small", "Small"], ["normal", "Normal"], ["large", "Heading"]]} onChange={(size) => set({ size })} /></Row>
          <Row label="Position"><Select value={widget.align || "left"} options={[["left", "Left"], ["center", "Center"], ["right", "Right"]]} onChange={(align) => set({ align })} /></Row>
        </>
      )}
      {widget.type === "image" && <Row label="Address" hint="Starts with https://"><input className="form-control form-control-sm" type="url" defaultValue={widget.url || ""} onBlur={(e) => (/^https:\/\/\S+$/.test(e.target.value) || !e.target.value) && set({ url: e.target.value })} /></Row>}
      {widget.type === "ctl_date" && <div className="ins-row"><span>Dates at the start</span><DateChoice value={widget.date_range} onChange={(date_range) => set({ date_range })} name="Dates at the start" /></div>}

      {(chart || (control && widget.type !== "ctl_date")) && <Row label="Data source"><Select value={widget.source_id} empty="Choose a data source" options={sources.map((s) => [s.id, s.name])} onChange={changeSource} /></Row>}
      {control && widget.type !== "ctl_date" && source && (
        <Row label="Field" hint="It filters every chart on this page that uses the same data source.">
          <Select value={widget.control_field} empty="Choose a field" onChange={(control_field) => set({ control_field, default_value: null })}
            options={fields.filter((f) => !isTotal(f) && (widget.type !== "ctl_range" || ["number", "date"].includes(f.type))).map((f) => [f.id, f.name])} />
        </Row>
      )}

      {chart && source && (
        <>
          {uses.dimensions && (
            <fieldset><legend>{widget.type === "pivot" ? "Rows" : uses.dimensions > 1 ? "Dimensions" : "Dimension"}</legend>
              {dimensions.slice(0, uses.dimensions).map((d, i) => (
                <Dimension key={i} name={`Dimension ${i + 1}`} fields={fields} value={d} onChange={(v) => set({ dimensions: swap(dimensions, i, v), sort: null })}
                  onRemove={uses.dimensions > 1 ? () => set({ dimensions: swap(dimensions, i, null), sort: null }) : undefined} />
              ))}
              {dimensions.length < uses.dimensions && <button type="button" className="ins-add" onClick={() => set({ dimensions: [...dimensions, { field: (fields.find((f) => !isTotal(f) && !dimensions.some((d) => d.field === f.id)) || fields[0]).id }] })}><Plus size={13} /> Add a dimension</button>}
            </fieldset>
          )}
          {uses.breakdown && (
            <fieldset><legend>{widget.type === "pivot" ? "Columns" : "Split by"}</legend>
              <Dimension name="Split by" fields={fields} value={widget.breakdown} empty={widget.type === "pivot" ? undefined : "Nothing"} onChange={(breakdown) => set({ breakdown })} />
              {widget.breakdown && widget.type !== "pivot" && metrics.length > 1 && <small>Only the first metric is shown while the chart is split.</small>}
            </fieldset>
          )}
          <fieldset><legend>{widget.type === "scatter" ? "Metrics: across, up, size" : uses.metrics > 1 ? "Metrics" : "Metric"}</legend>
            {metrics.slice(0, uses.metrics).map((m, i) => (
              <Metric key={i} name={`Metric ${i + 1}`} fields={fields} value={m} onChange={(v) => set({ metrics: swap(metrics, i, v) })}
                onRemove={metrics.length > 1 || widget.type === "table" ? () => set({ metrics: swap(metrics, i, null), sort: null }) : undefined} />
            ))}
            {metrics.length < uses.metrics && <button type="button" className="ins-add" onClick={() => set({ metrics: [...metrics, { field: "*" }] })}><Plus size={13} /> Add a metric</button>}
          </fieldset>
          {uses.target && <Row label="Target"><input className="form-control form-control-sm" type="number" step="any" value={widget.target ?? ""} onChange={(e) => set({ target: e.target.value === "" ? null : Number(e.target.value) })} /></Row>}
          <fieldset><legend>Filters of this chart</legend><Filters fields={fields} value={widget.filters || []} onChange={(filters) => set({ filters })} /></fieldset>
          <fieldset><legend>Dates</legend>
            <Select name="Date field" value={widget.date_field} empty="Do not filter by date" options={dates.map((f) => [f.id, f.name])} onChange={(date_field) => set({ date_field })} />
            {widget.date_field && <DateChoice value={widget.date_range} inherit="Follow the date filter" onChange={(r) => set({ date_range: r.preset ? r : null })} name="Dates of this chart" />}
            {uses.compare && widget.date_field && <label className="ins-check"><input type="checkbox" checked={Boolean(widget.compare)} onChange={(e) => set({ compare: e.target.checked })} /> Compare with the period before</label>}
            {uses.compare && widget.compare && <Select name="What is better" value={widget.good_when || "up"} options={[["up", "Higher is better"], ["down", "Lower is better"]]} onChange={(good_when) => set({ good_when })} />}
          </fieldset>
          {uses.dimensions && (
            <fieldset><legend>Order and size</legend>
              <div className="ins-field">
                <Select name="Order by" value={widget.sort?.by} empty="Automatic order" options={sortable} onChange={(by) => set({ sort: by ? { by, dir: widget.sort?.dir || "desc" } : null })} />
                {widget.sort && <Select name="Direction" value={widget.sort.dir} options={[["desc", "High to low"], ["asc", "Low to high"]]} onChange={(dir) => set({ sort: { ...widget.sort, dir } })} />}
              </div>
              <Row label="Most rows to show"><input className="form-control form-control-sm" type="number" min={1} max={5000} placeholder="Automatic" value={widget.limit ?? ""} onChange={(e) => set({ limit: e.target.value ? Math.min(5000, Math.max(1, Math.round(Number(e.target.value)))) : null })} /></Row>
            </fieldset>
          )}
          {(uses.cross || uses.labels) && (
            <fieldset><legend>Behavior</legend>
              {uses.cross && <label className="ins-check"><input type="checkbox" checked={Boolean(widget.cross_filter)} onChange={(e) => set({ cross_filter: e.target.checked })} /> A click filters the other charts</label>}
              {uses.labels && <label className="ins-check"><input type="checkbox" checked={Boolean(widget.show_labels)} onChange={(e) => set({ show_labels: e.target.checked })} /> Show the values</label>}
              {uses.stack && widget.breakdown && <label className="ins-check"><input type="checkbox" checked={widget.stacked !== false} onChange={(e) => set({ stacked: e.target.checked })} /> Stack the parts</label>}
            </fieldset>
          )}
        </>
      )}
      <fieldset className="ins-box"><legend>Place on the page</legend>
        {[["x", "Left"], ["y", "Top"], ["w", "Width"], ["h", "Height"]].map(([k, text]) => (
          <label key={k}><span>{text}</span><input className="form-control form-control-sm" type="number" value={widget[k]} onChange={(e) => e.target.value !== "" && set(clampBox({ ...widget, [k]: Math.round(Number(e.target.value)) }))} /></label>
        ))}
      </fieldset>
    </aside>
  );
}
