import { Copy, GripVertical, Trash2 } from "lucide-react";
import { useLayoutEffect, useRef, useState } from "react";

import { CHARTS } from "./charts";
import { bottomOf, clampBox, COLUMNS, copyWidget, settle } from "./model";
import WidgetView from "./WidgetView";

const ROW = 40;
const GAP = 12;

/** The dashboard grid: 12 columns, items can be dragged, resized and moved with the arrow keys. */
export default function Canvas({ page, editing, selected, onSelect, onChange, ...shared }) {
  const ref = useRef(null);
  const [width, setWidth] = useState(0);
  const [draft, setDraft] = useState(null); // layout while the pointer is down

  useLayoutEffect(() => {
    const measure = () => setWidth((old) => ref.current?.clientWidth || old); // hidden for a moment: keep the charts
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, []);

  const widgets = draft || page.widgets;
  const narrow = width > 0 && width < 620;
  const cell = (width + GAP) / COLUMNS;

  const grab = (widget, mode) => (event) => {
    if (event.button !== 0) return;
    event.preventDefault();
    event.stopPropagation();
    onSelect(widget.id);
    const handle = event.currentTarget;
    handle.setPointerCapture(event.pointerId);
    const from = { x: event.clientX, y: event.clientY };
    let result = null;
    const move = (e) => {
      const dx = Math.round((e.clientX - from.x) / cell);
      const dy = Math.round((e.clientY - from.y) / (ROW + GAP));
      const box = mode === "move"
        ? clampBox({ ...widget, x: widget.x + dx, y: widget.y + dy })
        : clampBox({ ...widget, w: Math.min(COLUMNS - widget.x, widget.w + dx), h: widget.h + dy });
      result = settle(page.widgets.map((w) => (w.id === widget.id ? { ...w, ...box } : w)), widget.id);
      setDraft(result);
    };
    const stop = (keep) => () => {
      handle.removeEventListener("pointermove", move);
      handle.removeEventListener("pointerup", done);
      handle.removeEventListener("pointercancel", cancel);
      setDraft(null);
      if (keep && result && JSON.stringify(result) !== JSON.stringify(page.widgets)) onChange(result);
    };
    const done = stop(true);
    const cancel = stop(false);
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", done);
    handle.addEventListener("pointercancel", cancel);
  };

  const remove = (id) => { onSelect(null); onChange(page.widgets.filter((w) => w.id !== id)); };
  const duplicate = (w) => {
    const copy = copyWidget(w, { y: Math.min(500, bottomOf(page.widgets)) });
    onChange([...page.widgets, copy]);
    onSelect(copy.id);
  };
  const keys = (widget) => (event) => {
    if (event.target !== event.currentTarget) return; // typing in a field, not on the frame
    const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
    if (step) {
      event.preventDefault();
      const box = clampBox(event.shiftKey
        ? { ...widget, w: Math.min(COLUMNS - widget.x, widget.w + step[0]), h: widget.h + step[1] }
        : { ...widget, x: widget.x + step[0], y: widget.y + step[1] });
      onChange(settle(page.widgets.map((w) => (w.id === widget.id ? { ...w, ...box } : w)), widget.id));
    } else if (event.key === "Delete" || event.key === "Backspace") {
      event.preventDefault();
      remove(widget.id);
    } else if (event.key === "Enter") onSelect(widget.id);
  };

  // Reading order (also for the keyboard) is top to bottom, left to right
  const ordered = [...widgets].sort((a, b) => a.y - b.y || a.x - b.x);
  return (
    <div ref={ref} className={`ins-canvas ${editing ? "is-editing" : ""}`} onPointerDown={editing ? (e) => e.target === ref.current && onSelect(null) : undefined}
      style={narrow ? undefined : { height: bottomOf(widgets) * (ROW + GAP) + (editing ? 160 : 0) }}>
      {width > 0 && ordered.map((w) => {
        const name = w.title || CHARTS[w.type]?.name || "item";
        const height = w.h * (ROW + GAP) - GAP;
        const place = narrow
          ? { position: "relative", [["text", "scorecard"].includes(w.type) ? "minHeight" : "height"]: height, marginBottom: GAP }
          : { left: w.x * cell, top: w.y * (ROW + GAP), width: w.w * cell - GAP, height };
        return (
          <div key={w.id} className={`ins-item ${selected === w.id ? "is-selected" : ""} is-${w.type}`} style={place}
            {...(editing && { tabIndex: 0, role: "group", "aria-label": `${name}. Arrow keys move it, Shift and arrow keys resize it, Delete removes it.`, onKeyDown: keys(w), onPointerDown: () => onSelect(w.id) })}>
            <WidgetView widget={w} page={page} editing={editing} {...shared} />
            {editing && (
              <>
                {!narrow && <button type="button" className="ins-move" aria-label={`Move ${name}`} tabIndex={-1} onPointerDown={grab(w, "move")}><GripVertical size={15} /></button>}
                <div className="ins-tools" onPointerDown={(e) => e.stopPropagation()}>
                  <button type="button" aria-label={`Copy ${name}`} title="Copy" onClick={() => duplicate(w)}><Copy size={14} /></button>
                  <button type="button" aria-label={`Remove ${name}`} title="Remove" onClick={() => remove(w.id)}><Trash2 size={14} /></button>
                </div>
                {!narrow && <span className="ins-resize" onPointerDown={grab(w, "resize")} />}
              </>
            )}
          </div>
        );
      })}
      {!widgets.length && <div className="ins-empty">{editing ? "This page is empty. Add a chart, a filter or text with the buttons above." : "This page is empty."}</div>}
    </div>
  );
}
