import { useEffect, useMemo, useState } from "react";
import { ArrowDown, ArrowUp, ArrowUpDown, Search } from "lucide-react";

const ROWS_PER_PAGE = 10;

export const SEVERITY_COLORS = {
  Critical: "#a50e0e",
  High: "#d93025",
  Medium: "#e37400",
  Low: "#1a73e8",
  Info: "#5f6368",
};

export const scoreColor = (score) =>
  score >= 80 ? "#1e8e3e" : score >= 60 ? "#1a73e8" : score >= 40 ? "#e37400" : "#d93025";

export const dateTime = (value) => {
  const d = new Date(value || NaN);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString();
};

export function Card({ icon: Icon, title, note, actions, children, className = "" }) {
  return (
    <section className={`rpt-card ${className}`}>
      <div className="rpt-card-head">
        <div>
          <h3 className="rpt-card-title">
            {Icon && <Icon size={15} color="#1a73e8" aria-hidden="true" />}
            {title}
          </h3>
          {note && <p>{note}</p>}
        </div>
        {actions}
      </div>
      {children}
    </section>
  );
}

export function SeverityTag({ level }) {
  return (
    <span className="rpt-tag" style={{ "--tag": SEVERITY_COLORS[level] || SEVERITY_COLORS.Info }}>
      {level || "Info"}
    </span>
  );
}

/** A number with a thin bar behind it. `max` sets the full width. */
export function ValueBar({ value, max = 100, color = "#1a73e8" }) {
  if (value === null || value === undefined) return <span className="text-muted">—</span>;
  const width = max > 0 ? Math.max(0, Math.min(100, (value / max) * 100)) : 0;
  return (
    <div className="rpt-heatbar-cell">
      <strong className="rpt-num">{value}</strong>
      <div className="rpt-heatbar-track" aria-hidden="true">
        <div className="rpt-heatbar-fill" style={{ width: `${width}%`, background: color }} />
      </div>
    </div>
  );
}

/** Horizontal bars. With onSelect every row becomes a button that filters the report. */
export function BarList({ items, max, onSelect, selected, unit = "" }) {
  const top = max ?? Math.max(1, ...items.map((i) => i.value));
  return (
    <ul className="rpt-bars">
      {items.map((item) => {
        const inner = (
          <>
            <span className="rpt-bar-label">{item.label}</span>
            <span className="rpt-bar-track" aria-hidden="true">
              <span style={{ width: `${(item.value / top) * 100}%`, background: item.color || "#1a73e8" }} />
            </span>
            <span className="rpt-bar-value">
              {item.value}
              {unit}
            </span>
          </>
        );
        const isOn = selected === item.key;
        return (
          <li key={item.key} title={item.title || item.label}>
            {onSelect ? (
              <button
                type="button"
                className={`rpt-bar ${isOn ? "is-on" : ""} ${selected && selected !== "All" && !isOn ? "is-dim" : ""}`}
                aria-pressed={isOn}
                onClick={() => onSelect(isOn ? "All" : item.key)}
              >
                {inner}
              </button>
            ) : (
              <div className="rpt-bar">{inner}</div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

const isEmpty = (v) => v === null || v === undefined || v === "";

function compare(a, b) {
  if (typeof a === "number" && typeof b === "number") return a - b;
  return String(a).localeCompare(String(b));
}

/**
 * Sortable, searchable, paged table.
 * columns: { key, label, value?(row) used for sorting, render?(row), sort: false to switch off, width }
 */
export function DataTable({ columns, rows, rowKey, searchText, placeholder, sort, empty = "Nothing to show.", tools, highlight }) {
  const [order, setOrder] = useState(sort || { key: "", dir: "desc" });
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);

  const list = useMemo(() => {
    const q = query.trim().toLowerCase();
    const found = q && searchText ? rows.filter((r) => searchText(r).toLowerCase().includes(q)) : rows;
    const col = columns.find((c) => c.key === order.key);
    if (!col) return found;
    const read = col.value || ((r) => r[col.key]);
    const dir = order.dir === "asc" ? 1 : -1;
    return [...found].sort((a, b) => {
      const x = read(a);
      const y = read(b);
      if (isEmpty(x) || isEmpty(y)) return isEmpty(x) - isEmpty(y); // missing values always last
      return compare(x, y) * dir;
    });
  }, [rows, columns, order, query, searchText]);

  useEffect(() => setPage(1), [rows, query, order]);

  const pages = Math.max(1, Math.ceil(list.length / ROWS_PER_PAGE));
  const current = Math.min(page, pages);
  const start = (current - 1) * ROWS_PER_PAGE;

  const sortOn = (key) =>
    setOrder((o) => (o.key === key ? { key, dir: o.dir === "asc" ? "desc" : "asc" } : { key, dir: "desc" }));

  return (
    <>
      {(searchText || tools) && (
        <div className="rpt-table-tools">
          {tools}
          {searchText && (
            <label className="rpt-search">
              <Search size={13} aria-hidden="true" />
              <input
                type="search"
                value={query}
                placeholder={placeholder || "Search"}
                aria-label={placeholder || "Search"}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
          )}
        </div>
      )}

      {list.length === 0 ? (
        <div className="empty-state py-4">{query ? "Nothing matches your search." : empty}</div>
      ) : (
        <>
          <div className="table-responsive">
            <table className="rpt-table">
              <thead>
                <tr>
                  {columns.map((c) => {
                    const active = order.key === c.key;
                    const Icon = !active ? ArrowUpDown : order.dir === "asc" ? ArrowUp : ArrowDown;
                    return (
                      <th
                        key={c.key}
                        style={{ minWidth: c.width }}
                        aria-sort={active ? (order.dir === "asc" ? "ascending" : "descending") : undefined}
                      >
                        {c.sort === false ? (
                          c.label
                        ) : (
                          <button type="button" className="rpt-sort" onClick={() => sortOn(c.key)}>
                            {c.label}
                            <Icon size={11} className={active ? "text-primary" : "opacity-50"} aria-hidden="true" />
                          </button>
                        )}
                      </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody>
                {list.slice(start, start + ROWS_PER_PAGE).map((r, i) => (
                  <tr key={rowKey ? rowKey(r) : start + i} className={highlight?.(r) ? "is-current" : undefined}>
                    {columns.map((c) => (
                      <td key={c.key}>{c.render ? c.render(r) : isEmpty(r[c.key]) ? "—" : r[c.key]}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="rpt-table-footer">
            <span>
              {start + 1}–{Math.min(start + ROWS_PER_PAGE, list.length)} of {list.length}
            </span>
            {pages > 1 && (
              <div className="d-flex gap-2">
                <button type="button" className="btn btn-sm btn-outline-secondary" disabled={current <= 1} onClick={() => setPage(current - 1)}>
                  Previous
                </button>
                <button type="button" className="btn btn-sm btn-outline-secondary" disabled={current >= pages} onClick={() => setPage(current + 1)}>
                  Next
                </button>
              </div>
            )}
          </div>
        </>
      )}
    </>
  );
}
