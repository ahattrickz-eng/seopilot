import { ChevronDown, Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { DATE_PRESETS, format } from "./model";

export function DateChoice({ value, onChange, name = "Dates", inherit = "" }) {
  const range = value || { preset: inherit ? "" : "all" };
  const set = (change) => onChange({ ...range, ...change });
  return (
    <div className="ins-date">
      <select className="form-select form-select-sm" aria-label={name} value={range.preset || ""} onChange={(e) => set({ preset: e.target.value })}>
        {inherit && <option value="">{inherit}</option>}
        {DATE_PRESETS.map(([k, text]) => <option key={k} value={k}>{text}</option>)}
      </select>
      {range.preset === "custom" && (
        <>
          <input type="date" className="form-control form-control-sm" aria-label="From" value={range.start || ""} onChange={(e) => set({ start: e.target.value || null })} />
          <input type="date" className="form-control form-control-sm" aria-label="Until" value={range.end || ""} onChange={(e) => set({ end: e.target.value || null })} />
        </>
      )}
    </div>
  );
}

/** Sends what was typed once the typing stops. */
function useTyped(value, onChange) {
  const [text, setText] = useState(value);
  const send = useRef(onChange);
  send.current = onChange;
  const outside = JSON.stringify(value);
  useEffect(() => { setText(JSON.parse(outside)); }, [outside]);
  useEffect(() => {
    if (JSON.stringify(text) === outside) return undefined;
    const timer = setTimeout(() => send.current(text), 400);
    return () => clearTimeout(timer);
  }, [text]); // eslint-disable-line react-hooks/exhaustive-deps
  return [text, setText];
}

function Pick({ widget, data, value, onChange, onSearch }) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const ref = useRef(null);
  const chosen = Array.isArray(value) ? value : [];
  const options = data?.options || [];
  const column = { type: data?.field?.type };

  useEffect(() => {
    if (!open) return undefined;
    const away = (e) => !ref.current?.contains(e.target) && setOpen(false);
    const escape = (e) => e.key === "Escape" && setOpen(false);
    document.addEventListener("pointerdown", away);
    document.addEventListener("keydown", escape);
    return () => { document.removeEventListener("pointerdown", away); document.removeEventListener("keydown", escape); };
  }, [open]);
  useEffect(() => {
    const timer = setTimeout(() => onSearch(search), 300);
    return () => clearTimeout(timer);
  }, [search]); // eslint-disable-line react-hooks/exhaustive-deps

  const toggle = (v) => onChange(chosen.includes(v) ? chosen.filter((c) => c !== v) : [...chosen, v]);
  const text = chosen.length === 0 ? "All" : chosen.length === 1 ? format(chosen[0], column) : `${chosen.length} selected`;
  return (
    <div className="ins-pick" ref={ref}>
      <button type="button" aria-haspopup="true" aria-expanded={open} aria-label={`${widget.title || data?.field?.name || "Filter"}: ${text}`} onClick={() => setOpen(!open)}>
        <span>{text}</span><ChevronDown size={14} />
      </button>
      {open && (
        <div className="ins-pick-list">
          <label className="ins-search"><Search size={13} /><input autoFocus value={search} placeholder="Search" aria-label="Search the choices" onChange={(e) => setSearch(e.target.value)} /></label>
          <div>
            {options.map((o) => (
              <label key={JSON.stringify(o.value)}>
                <input type="checkbox" checked={chosen.includes(o.value)} onChange={() => toggle(o.value)} />
                <span>{format(o.value, column)}</span><small>{o.count.toLocaleString()}</small>
              </label>
            ))}
            {!options.length && <p>Nothing found</p>}
          </div>
          <button type="button" className="btn btn-sm btn-link" disabled={!chosen.length} onClick={() => onChange([])}>Clear</button>
        </div>
      )}
    </div>
  );
}

function TypedText({ widget, value, onChange }) {
  const [text, setText] = useTyped(value || "", onChange);
  return <input type="search" className="form-control form-control-sm" placeholder="Type to filter" aria-label={widget.title || "Filter"} value={text} onChange={(e) => setText(e.target.value)} />;
}

function Between({ widget, data, value, onChange }) {
  const [range, setRange] = useTyped(Array.isArray(value) ? value : ["", ""], onChange);
  const type = data?.field?.type === "date" ? "date" : "number";
  const set = (i) => (e) => setRange(range.map((v, n) => (n === i ? e.target.value : v)));
  return (
    <div className="ins-between">
      <input type={type} className="form-control form-control-sm" placeholder="From" aria-label={`${widget.title || "Range"}: from`} value={range[0] ?? ""} onChange={set(0)} />
      <input type={type} className="form-control form-control-sm" placeholder="To" aria-label={`${widget.title || "Range"}: to`} value={range[1] ?? ""} onChange={set(1)} />
    </div>
  );
}

export default function Control({ widget, data, value, onChange, onSearch }) {
  if (widget.type === "ctl_date") return <DateChoice value={value || widget.date_range} onChange={onChange} name={widget.title || "Dates"} />;
  const current = value === undefined ? widget.default_value : value;
  if (widget.type === "ctl_select") return <Pick widget={widget} data={data} value={current} onChange={onChange} onSearch={onSearch} />;
  if (widget.type === "ctl_search") return <TypedText widget={widget} value={current} onChange={onChange} />;
  return <Between widget={widget} data={data} value={current} onChange={onChange} />;
}
