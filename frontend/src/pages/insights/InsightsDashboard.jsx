import {
  ArrowLeft, CalendarClock, CalendarDays, Check, Download, FileDown, Filter, Image as ImageIcon, Minus, Pencil, Plus, Redo2, RefreshCw,
  Search, Share2, SlidersHorizontal, Type, Undo2, X,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import Canvas from "../../components/insights/Canvas";
import { CHARTS } from "../../components/insights/charts";
import Dialog from "../../components/insights/Dialog";
import { copyWidget, freeSpot, newWidget, uid } from "../../components/insights/model";
import Panel from "../../components/insights/Panel";
import { ScheduleDialog, ShareDialog } from "../../components/insights/ShareDialogs";
import AddSource from "../../components/insights/SourceForms";
import Loading from "../../components/Loading";
import { getDashboard, getShared, getSources, ownerData, saveBlob, saveDashboard, sharedData } from "../../services/insightsService";
import "../../styles/insights.css";

const EMPTY_STATE = { controls: {}, cross: null };
const CONTROLS = [["ctl_date", "Dates", CalendarDays], ["ctl_select", "Drop-down", Filter], ["ctl_search", "Text search", Search], ["ctl_range", "From / to", SlidersHorizontal]];
const EXTRAS = [["text", "Text", Type], ["image", "Image", ImageIcon], ["divider", "Divider", Minus]];

/** Viewer state that both the owner's page and the shared page use. */
function useViewer(pages) {
  const [pageId, setPageId] = useState(null);
  const [states, setStates] = useState({}); // every page keeps its own filters
  const [tick, setTick] = useState(0);
  const pending = useRef(new Set());
  const page = pages?.find((p) => p.id === pageId) || pages?.[0];
  const state = states[page?.id] || EMPTY_STATE;
  const setState = useCallback((change) => setStates((all) => {
    const old = all[page?.id] || EMPTY_STATE;
    return { ...all, [page?.id]: typeof change === "function" ? change(old) : change };
  }), [page?.id]);
  const onBusy = useCallback((id, busy) => { if (busy) pending.current.add(id); else pending.current.delete(id); }, []);
  const active = Object.values(state.controls).some((v) => v != null && v !== "" && !(Array.isArray(v) && v.every((x) => x === ""))) || Boolean(state.cross);
  return { page, setPageId, state, setState, reset: () => setState(EMPTY_STATE), active, tick, refresh: () => setTick((t) => t + 1), onBusy, pending };
}

/** One PDF page per dashboard page, as large as the page itself, so nothing is cut in half. */
async function exportPdf(name, pages, viewer, node) {
  const [{ default: html2canvas }, { jsPDF }] = await Promise.all([import("html2canvas"), import("jspdf")]);
  const start = viewer.page.id;
  let pdf = null;
  try {
    for (const page of pages) {
      viewer.setPageId(page.id);
      await new Promise((done) => setTimeout(done, 400));
      for (let waited = 0; viewer.pending.current.size && waited < 60000; waited += 150) await new Promise((done) => setTimeout(done, 150));
      await new Promise((done) => setTimeout(done, 250));
      const shot = await html2canvas(node.current, { scale: 2, backgroundColor: "#f6f7fb", useCORS: true, logging: false, ignoreElements: (el) => el.classList?.contains("ins-menu") });
      const size = [shot.width / 2 + 40, shot.height / 2 + 70];
      const direction = size[0] > size[1] ? "landscape" : "portrait";
      if (pdf) pdf.addPage(size, direction); else pdf = new jsPDF({ unit: "px", format: size, orientation: direction, hotfixes: ["px_scaling"], compress: true });
      pdf.setFontSize(16);
      pdf.text(pages.length > 1 ? `${name} - ${page.name}` : name, 20, 32);
      pdf.addImage(shot.toDataURL("image/jpeg", 0.92), "JPEG", 20, 50, shot.width / 2, shot.height / 2);
    }
    pdf.save(`${name}.pdf`);
  } finally {
    viewer.setPageId(start);
  }
}

function PageTabs({ pages, page, onPick }) {
  if (pages.length < 2) return null;
  return <div className="ins-tabs" role="tablist" aria-label="Pages">{pages.map((p) => <button key={p.id} type="button" role="tab" aria-selected={p.id === page.id} onClick={() => onPick(p.id)}>{p.name}</button>)}</div>;
}

export default function InsightsDashboard() {
  const { dashboardId } = useParams();
  const [params, setParams] = useSearchParams();
  const editing = params.get("edit") === "1";
  const [dashboard, setDashboard] = useState(null);
  const [design, setDesign] = useState(null); // { name, pages } as it is on screen
  const [past, setPast] = useState([]);
  const [future, setFuture] = useState([]);
  const [sources, setSources] = useState([]);
  const [selected, setSelected] = useState(null);
  const [status, setStatus] = useState("saved"); // saved | waiting | saving | failed
  const [error, setError] = useState("");
  const [dialog, setDialog] = useState(null);
  const [exporting, setExporting] = useState(false);
  const board = useRef(null);
  const viewer = useViewer(design?.pages);
  const { page } = viewer;

  // Saving happens by itself. Refs, because it also runs while the page is being closed.
  const live = useRef({ revision: 0, design: null, savedText: "", saving: null, dead: false });
  live.current.design = design;

  useEffect(() => {
    let alive = true;
    Promise.all([getDashboard(dashboardId), getSources()]).then(([d, s]) => {
      if (!alive) return;
      const first = { name: d.name, pages: d.pages };
      live.current = { revision: d.revision, design: first, savedText: JSON.stringify(first), saving: null, dead: false };
      setDashboard(d);
      setDesign(first);
      setSources(s);
      setPast([]);
      setFuture([]);
    }).catch((e) => alive && setError(e.message));
    return () => { alive = false; };
  }, [dashboardId]);

  const save = useCallback(async () => {
    const now = live.current;
    if (now.saving) await now.saving; // one at a time, in order
    const text = JSON.stringify(now.design);
    if (!now.design || text === now.savedText || now.dead) return;
    setStatus("saving");
    now.saving = saveDashboard(dashboardId, { ...now.design, name: now.design.name.trim() || "Untitled dashboard", revision: now.revision })
      .then((d) => { now.revision = d.revision; now.savedText = text; setStatus(JSON.stringify(now.design) === text ? "saved" : "waiting"); setError(""); })
      .catch((e) => { if (e.response?.status === 409) now.dead = true; setStatus("failed"); setError(e.message); })
      .finally(() => { now.saving = null; });
    await now.saving;
  }, [dashboardId]);

  useEffect(() => {
    if (!design || JSON.stringify(design) === live.current.savedText) return undefined;
    setStatus("waiting");
    const timer = setTimeout(save, 1200);
    return () => clearTimeout(timer);
  }, [design, save]);
  useEffect(() => () => { save(); }, [save]);
  useEffect(() => {
    const warn = (e) => { if (JSON.stringify(live.current.design) !== live.current.savedText) { save(); e.preventDefault(); } };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [save]);

  /** Every change goes through here. Typing in one box counts as one step for undo. */
  const lastStep = useRef({ tag: "", at: 0 });
  const change = (next, tag = "") => {
    const now = Date.now();
    const same = tag && lastStep.current.tag === tag && now - lastStep.current.at < 1500;
    lastStep.current = { tag, at: now };
    if (!same) setPast((p) => [...p.slice(-49), design]);
    setFuture([]);
    setDesign(next);
  };
  const setWidgets = (widgets, tag) => change({ ...design, pages: design.pages.map((p) => (p.id === page.id ? { ...p, widgets } : p)) }, tag);
  const step = (from, setFrom, setTo) => {
    if (!from.length) return;
    setTo((list) => [...list, design]);
    setDesign(from[from.length - 1]);
    setFrom(from.slice(0, -1));
    lastStep.current = { tag: "", at: 0 };
  };
  const undo = () => step(past, setPast, setFuture);
  const redo = () => step(future, setFuture, setPast);
  const keys = useRef({});
  keys.current = { undo, redo };
  useEffect(() => {
    if (!editing) return undefined;
    const press = (e) => {
      if (!(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== "z" || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
      e.preventDefault();
      if (e.shiftKey) keys.current.redo(); else keys.current.undo();
    };
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  }, [editing]);

  if (!design) return error ? <div className="alert alert-danger">{error} <Link to="/insights">Back to the dashboards</Link></div> : <Loading label="Loading the dashboard..." />;

  const add = (type) => {
    const needsData = CHARTS[type] || ["ctl_select", "ctl_search", "ctl_range"].includes(type);
    if (needsData && !sources.length) { setDialog({ kind: "source", then: type }); return; }
    const used = page.widgets.map((w) => w.source_id).filter(Boolean).pop();
    place(newWidget(type, sources.find((s) => s.id === used) || sources[0], 0));
  };
  const place = (widget) => {
    setWidgets([...page.widgets, { ...widget, ...freeSpot(page.widgets, widget) }]);
    setSelected(widget.id);
    setTimeout(() => board.current?.querySelector(".ins-item.is-selected")?.scrollIntoView({ block: "nearest", behavior: "smooth" }), 50);
  };
  const current = page.widgets.find((w) => w.id === selected);
  const pageAction = {
    add: () => { const p = { id: uid(), name: `Page ${design.pages.length + 1}`, widgets: [] }; change({ ...design, pages: [...design.pages, p] }); viewer.setPageId(p.id); },
    copy: () => { const p = { id: uid(), name: `${page.name.slice(0, 50)} (copy)`, widgets: page.widgets.map((w) => copyWidget(w)) }; change({ ...design, pages: [...design.pages, p] }); viewer.setPageId(p.id); },
    remove: () => { change({ ...design, pages: design.pages.filter((p) => p.id !== page.id) }); viewer.setPageId(null); setDialog(null); },
  };
  const pdf = async () => {
    setExporting(true);
    setError("");
    try { await exportPdf(design.name, design.pages, viewer, board); } catch (e) { setError(`The PDF could not be made: ${e.message}`); } finally { setExporting(false); }
  };
  const finish = async () => { await save(); setSelected(null); setParams({}); };

  return (
    <div className={`ins-page ${editing && current ? "has-panel" : ""}`}>
      <div className="ins-bar">
        <Link to="/insights" className="ins-icon" aria-label="All dashboards"><ArrowLeft size={18} /></Link>
        {editing ? <input className="ins-title" aria-label="Name of the dashboard" maxLength={120} value={design.name} onChange={(e) => change({ ...design, name: e.target.value }, "name")} /> : <h2>{design.name}</h2>}
        {editing && <span className={`ins-status is-${status}`} role="status">{{ saved: "Saved", waiting: "Saving…", saving: "Saving…", failed: "Not saved" }[status]}</span>}
        <div className="ins-actions">
          {viewer.active && <button type="button" className="btn btn-sm btn-outline-secondary" onClick={viewer.reset}><X size={14} /> Clear filters</button>}
          {editing ? (
            <>
              <button type="button" className="ins-icon" aria-label="Undo" title="Undo (Ctrl+Z)" disabled={!past.length} onClick={undo}><Undo2 size={17} /></button>
              <button type="button" className="ins-icon" aria-label="Redo" title="Redo (Ctrl+Shift+Z)" disabled={!future.length} onClick={redo}><Redo2 size={17} /></button>
              <button type="button" className="btn btn-sm btn-primary" onClick={finish}><Check size={15} /> Done</button>
            </>
          ) : (
            <>
              <button type="button" className="btn btn-sm btn-outline-secondary" onClick={viewer.refresh}><RefreshCw size={14} /> Update</button>
              <button type="button" className="btn btn-sm btn-outline-secondary" disabled={exporting} onClick={pdf}><Download size={14} /> {exporting ? "Making the PDF…" : "PDF"}</button>
              <button type="button" className="btn btn-sm btn-outline-secondary" title="Save the design, without the data" onClick={() => saveBlob(new Blob([JSON.stringify(design, null, 2)], { type: "application/json" }), `${design.name}.json`)}><FileDown size={14} /> Design</button>
              <button type="button" className="btn btn-sm btn-outline-secondary" onClick={() => setDialog({ kind: "schedule" })}><CalendarClock size={14} /> Email</button>
              <button type="button" className="btn btn-sm btn-outline-secondary" onClick={() => setDialog({ kind: "share" })}><Share2 size={14} /> Share</button>
              <button type="button" className="btn btn-sm btn-primary" onClick={() => setParams({ edit: "1" })}><Pencil size={14} /> Edit</button>
            </>
          )}
        </div>
      </div>
      {error && <div className="alert alert-danger" role="alert">{error}{live.current.dead && <button type="button" className="btn btn-sm btn-outline-danger ms-2" onClick={() => { live.current.savedText = JSON.stringify(design); window.location.reload(); }}>Reload</button>}</div>}

      {editing && (
        <div className="ins-toolbar" role="toolbar" aria-label="Add to the page">
          {Object.entries(CHARTS).map(([id, c]) => <button key={id} type="button" onClick={() => add(id)}><c.icon size={16} /><span>{c.name}</span></button>)}
          <i />
          {CONTROLS.map(([id, text, Icon]) => <button key={id} type="button" onClick={() => add(id)}><Icon size={16} /><span>{text}</span></button>)}
          <i />
          {EXTRAS.map(([id, text, Icon]) => <button key={id} type="button" onClick={() => add(id)}><Icon size={16} /><span>{text}</span></button>)}
        </div>
      )}
      {editing ? (
        <div className="ins-pages">
          <div className="ins-tabs" role="tablist" aria-label="Pages">{design.pages.map((p) => <button key={p.id} type="button" role="tab" aria-selected={p.id === page.id} onClick={() => { viewer.setPageId(p.id); setSelected(null); }}>{p.name}</button>)}</div>
          <input className="form-control form-control-sm" aria-label="Name of this page" maxLength={60} value={page.name} onChange={(e) => change({ ...design, pages: design.pages.map((p) => (p.id === page.id ? { ...p, name: e.target.value } : p)) }, "page")}
            onBlur={() => !page.name.trim() && change({ ...design, pages: design.pages.map((p) => (p.id === page.id ? { ...p, name: "Page" } : p)) }, "page")} />
          <button type="button" className="ins-add" disabled={design.pages.length >= 20} onClick={pageAction.add}><Plus size={13} /> Page</button>
          <button type="button" className="ins-add" disabled={design.pages.length >= 20} onClick={pageAction.copy}>Copy page</button>
          {design.pages.length > 1 && <button type="button" className="ins-add" onClick={() => setDialog({ kind: "page" })}>Delete page</button>}
          <button type="button" className="ins-add" onClick={() => setDialog({ kind: "source" })}><Plus size={13} /> Data source</button>
        </div>
      ) : <PageTabs pages={design.pages} page={page} onPick={viewer.setPageId} />}

      <div ref={board} className="ins-board">
        <Canvas key={page.id} page={page} editing={editing} selected={selected} onSelect={setSelected} onChange={setWidgets}
          state={viewer.state} setState={viewer.setState} source={ownerData} tick={viewer.tick} onBusy={viewer.onBusy} />
      </div>
      {editing && current && <Panel key={current.id} widget={current} sources={sources} onClose={() => setSelected(null)} onChange={(w) => setWidgets(page.widgets.map((x) => (x.id === w.id ? w : x)), w.id)} />}

      {dialog?.kind === "share" && <ShareDialog dashboard={dashboard} onClose={() => setDialog(null)} onChange={(share) => setDashboard({ ...dashboard, share })} />}
      {dialog?.kind === "schedule" && <ScheduleDialog dashboard={dashboard} onClose={() => setDialog(null)} />}
      {dialog?.kind === "source" && <AddSource sources={sources} onClose={() => setDialog(null)} onAdded={(s) => { setSources([s, ...sources]); const { then } = dialog; setDialog(null); if (then) place(newWidget(then, s, 0)); }} />}
      {dialog?.kind === "page" && <Dialog title={`Delete ${page.name}?`} onClose={() => setDialog(null)} footer={<><button type="button" className="btn btn-outline-secondary" onClick={() => setDialog(null)}>Keep it</button><button type="button" className="btn btn-danger" onClick={pageAction.remove}>Delete page</button></>}><p className="mb-0">You can still bring it back with Undo.</p></Dialog>}
    </div>
  );
}

/** Public page behind a share link: look, filter and download, without signing in. */
export function SharedInsights() {
  const { token } = useParams();
  const [dashboard, setDashboard] = useState(null);
  const [error, setError] = useState("");
  const [exporting, setExporting] = useState(false);
  const [source] = useState(() => sharedData(token));
  const board = useRef(null);
  const viewer = useViewer(dashboard?.pages);

  useEffect(() => {
    const tags = [["robots", "noindex, nofollow"], ["referrer", "no-referrer"]].map(([name, content]) => Object.assign(document.createElement("meta"), { name, content }));
    document.head.append(...tags);
    getShared(token).then((r) => setDashboard(r.dashboard)).catch((e) => setError(e.message));
    return () => tags.forEach((t) => t.remove());
  }, [token]);
  useEffect(() => {
    if (!dashboard) return undefined;
    const before = document.title;
    document.title = `${dashboard.name} | SEO Pilot`;
    return () => { document.title = before; };
  }, [dashboard]);

  if (error && !dashboard) return <main className="ins-shared"><div className="content-panel ins-start"><h5>Nothing to show here</h5><p>{error}</p></div></main>;
  if (!dashboard) return <Loading label="Loading the dashboard..." />;
  const pdf = async () => {
    setExporting(true);
    try { await exportPdf(dashboard.name, dashboard.pages, viewer, board); } catch (e) { setError(`The PDF could not be made: ${e.message}`); } finally { setExporting(false); }
  };
  return (
    <main className="ins-shared">
      <div className="ins-bar">
        <h2>{dashboard.name}</h2>
        <div className="ins-actions">
          {viewer.active && <button type="button" className="btn btn-sm btn-outline-secondary" onClick={viewer.reset}><X size={14} /> Clear filters</button>}
          <button type="button" className="btn btn-sm btn-outline-secondary" disabled={exporting} onClick={pdf}><Download size={14} /> {exporting ? "Making the PDF…" : "PDF"}</button>
        </div>
      </div>
      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      <PageTabs pages={dashboard.pages} page={viewer.page} onPick={viewer.setPageId} />
      <div ref={board} className="ins-board"><Canvas key={viewer.page.id} page={viewer.page} state={viewer.state} setState={viewer.setState} source={source} tick={viewer.tick} onBusy={viewer.onBusy} /></div>
      <p className="ins-foot">Made with <Link to="/">SEO Pilot</Link></p>
    </main>
  );
}
