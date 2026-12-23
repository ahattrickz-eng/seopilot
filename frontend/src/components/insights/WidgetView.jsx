import { AlertCircle, Download, FileSpreadsheet, Image as ImageIcon, MoreVertical, Table2, X } from "lucide-react";
import { Component, useEffect, useMemo, useRef, useState } from "react";

import { saveBlob } from "../../services/insightsService";
import { CHARTS, DataTable, makeColors } from "./charts";
import Control from "./Controls";

const isControl = (w) => w.type.startsWith("ctl_");
const LOOKS = ["id", "x", "y", "w", "h", "title", "show_labels", "stacked", "good_when", "target", "align", "size", "text", "url"];

/** Loads the data of one widget again whenever something that changes its numbers changes. */
function useData({ widget, page, state, source, tick, onBusy }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const needs = Boolean(CHARTS[widget.type]) || (isControl(widget) && widget.type !== "ctl_date");
  const key = useMemo(() => {
    const own = Object.fromEntries(Object.entries(widget).filter(([k]) => !LOOKS.includes(k)));
    if (isControl(widget)) return JSON.stringify([own, search]);
    const controls = page.widgets.filter(isControl).map((c) => [c.id, c.type, c.source_id, c.control_field, c.default_value, c.date_range]);
    const cross = state.cross && state.cross.widget_id !== widget.id ? state.cross : null;
    return JSON.stringify([own, controls, state.controls, cross]);
  }, [widget, page, state, search]);
  const latest = useRef(null);
  latest.current = { widget, page, state, source, search, onBusy };

  useEffect(() => {
    if (!needs) return undefined;
    let alive = true;
    const { onBusy: busy, widget: { id } } = latest.current;
    busy?.(id, true);
    setLoading(true);
    const timer = setTimeout(async () => {
      const now = latest.current;
      try {
        const result = await now.source.query(now.widget, now.page, { ...now.state, search: now.search });
        if (alive) { setData(result); setError(""); }
      } catch (problem) {
        if (alive) { setError(problem.message); setData(null); }
      } finally {
        if (alive) { setLoading(false); busy?.(id, false); }
      }
    }, 120);
    return () => { alive = false; clearTimeout(timer); busy?.(id, false); };
  }, [key, tick, needs]);
  return { data, error, loading, setSearch, kind: needs };
}

/** One broken chart must not take the whole dashboard down. */
class Safe extends Component {
  state = { failed: false };

  static getDerivedStateFromError() { return { failed: true }; }

  componentDidUpdate(before) {
    if (this.state.failed && before.of !== this.props.of) this.setState({ failed: false });
  }

  render() {
    return this.state.failed ? <p className="ins-note"><AlertCircle size={15} /> This chart cannot be drawn with these fields.</p> : this.props.children;
  }
}

function Static({ widget }) {
  if (widget.type === "divider") return <hr className="ins-divider" />;
  if (widget.type === "image") {
    return widget.url ? <img className="ins-image" src={widget.url} alt={widget.title || ""} referrerPolicy="no-referrer" crossOrigin="anonymous" /> : <p className="ins-note">Add the address of an image</p>;
  }
  return <p className={`ins-text is-${widget.size || "normal"}`} style={{ textAlign: widget.align }}>{widget.text}</p>;
}

function Menu({ widget, page, state, source, asTable, setAsTable, card, onError }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const away = (e) => !ref.current?.contains(e.target) && setOpen(false);
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [open]);
  const run = (work) => async () => {
    setOpen(false);
    try { await work(); } catch (error) { onError(error.message); }
  };
  const picture = async () => {
    const { default: html2canvas } = await import("html2canvas");
    const canvas = await html2canvas(card.current, { scale: 2, backgroundColor: "#ffffff", useCORS: true, logging: false, ignoreElements: (el) => el.classList?.contains("ins-menu") });
    await new Promise((done) => canvas.toBlob((blob) => { saveBlob(blob, `${widget.title || "chart"}.png`); done(); }));
  };
  const canFlip = !["table", "scorecard", "gauge"].includes(widget.type);
  return (
    <div className="ins-menu" ref={ref} onKeyDown={(e) => e.key === "Escape" && setOpen(false)}>
      <button type="button" className="ins-icon" aria-label={`Options for ${widget.title || "this chart"}`} aria-expanded={open} onClick={() => setOpen(!open)}><MoreVertical size={16} /></button>
      {open && (
        <div>
          {canFlip && <button type="button" onClick={run(() => setAsTable(!asTable))}><Table2 size={14} /> {asTable ? "Show the chart" : "Show as table"}</button>}
          <button type="button" onClick={run(() => source.export("csv", widget, page, state))}><Download size={14} /> Data as CSV</button>
          <button type="button" onClick={run(() => source.export("xlsx", widget, page, state))}><FileSpreadsheet size={14} /> Data as Excel</button>
          <button type="button" onClick={run(picture)}><ImageIcon size={14} /> Picture (PNG)</button>
        </div>
      )}
    </div>
  );
}

export default function WidgetView({ widget, page, state, setState, source, tick, editing, onBusy }) {
  const { data, error, loading, setSearch, kind } = useData({ widget, page, state, source, tick, onBusy });
  const [asTable, setAsTable] = useState(false);
  const [problem, setProblem] = useState("");
  const colorOf = useMemo(() => makeColors(), [widget.type, widget.source_id, widget.breakdown?.field, widget.dimensions?.[0]?.field]);
  const card = useRef(null);
  const chart = CHARTS[widget.type];

  if (!chart && !isControl(widget)) return <div className="ins-static"><Static widget={widget} /></div>;

  if (isControl(widget)) {
    const change = (value) => setState((s) => ({ ...s, controls: { ...s.controls, [widget.id]: value } }));
    return (
      <div className="ins-control">
        <span>{widget.title || data?.field?.name || "Filter"}</span>
        {error ? <p className="ins-note">{error}</p> : <Control widget={widget} data={data} value={state.controls[widget.id]} onChange={change} onSearch={setSearch} />}
      </div>
    );
  }

  const picked = state.cross?.widget_id === widget.id ? state.cross : null;
  const onPick = widget.cross_filter && chart.uses.cross && !editing
    ? (value) => setState((s) => ({ ...s, cross: s.cross?.widget_id === widget.id && s.cross.value === value ? null : { widget_id: widget.id, value } }))
    : null;
  const Chart = chart.component;
  const empty = data && !data.rows?.length;
  return (
    <section className="ins-card" ref={card} aria-label={widget.title || chart.name} aria-busy={loading}>
      <header>
        <h4>{widget.title}</h4>
        {picked && <button type="button" className="ins-chip" onClick={() => setState((s) => ({ ...s, cross: null }))}>Filter on <X size={12} /></button>}
        {data && !editing && <Menu {...{ widget, page, state, source, asTable, setAsTable, card, onError: setProblem }} />}
      </header>
      {problem && <p className="ins-note" role="alert"><AlertCircle size={15} /> {problem}</p>}
      <div className={`ins-plot ${loading && data ? "is-old" : ""}`}>
        {error && <p className="ins-note" role="alert"><AlertCircle size={15} /> {error}</p>}
        {!data && !error && kind && <p className="ins-note">Loading…</p>}
        {empty && <p className="ins-note">No data for this choice</p>}
        {data && !empty && (
          <Safe of={data}>
            {asTable ? <DataTable result={data} totals /> : <Chart result={data} widget={widget} colorOf={colorOf} onPick={onPick} picked={picked} />}
          </Safe>
        )}
      </div>
    </section>
  );
}
