/** Names, formatting and layout rules of Insights Studio. No React in here. */

export const COLUMNS = 12;

export const DATE_PRESETS = [
  ["all", "All time"], ["today", "Today"], ["yesterday", "Yesterday"], ["last_7", "Last 7 days"],
  ["last_14", "Last 14 days"], ["last_28", "Last 28 days"], ["last_30", "Last 30 days"], ["last_90", "Last 90 days"],
  ["last_365", "Last 365 days"], ["this_month", "This month"], ["last_month", "Last month"],
  ["this_quarter", "This quarter"], ["this_year", "This year"], ["last_12_months", "Last 12 months"], ["custom", "Custom dates"],
];
export const GRAINS = [
  ["hour", "Hour"], ["day", "Day"], ["week", "Week"], ["month", "Month"], ["quarter", "Quarter"], ["year", "Year"], ["weekday", "Day of the week"],
];
export const AGGS = [
  ["sum", "Sum"], ["avg", "Average"], ["min", "Lowest"], ["max", "Highest"], ["median", "Median"], ["count", "Count"], ["count_distinct", "Count unique"],
];
export const FILTER_OPS = [
  ["eq", "is"], ["neq", "is not"], ["contains", "contains"], ["not_contains", "does not contain"], ["starts_with", "starts with"],
  ["gt", "greater than"], ["gte", "at least"], ["lt", "less than"], ["lte", "at most"], ["is_null", "is empty"], ["not_null", "is not empty"],
];
export const TYPE_LABELS = { text: "Text", number: "Number", date: "Date", boolean: "Yes / No" };

export const uid = () => Math.random().toString(36).slice(2, 14).padEnd(12, "0");
export const label = (pairs, key) => pairs.find(([k]) => k === key)?.[1] || key;
/** Deep copy with new ids, so a copied page or chart never clashes with the original. */
export const copyWidget = (w, extra = {}) => ({ ...structuredClone(w), id: uid(), ...extra });

/* ---------------------------------------------------------------- formatting */
const full = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });
const short = new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 });
const percent = new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 1 });

export function formatDate(value, grain) {
  const day = new Date(value.length > 10 ? `${value}Z` : `${value}T00:00:00Z`);
  if (Number.isNaN(day.getTime())) return value;
  const show = (options) => day.toLocaleString(undefined, { timeZone: "UTC", ...options });
  if (grain === "year") return String(day.getUTCFullYear());
  if (grain === "quarter") return `Q${Math.floor(day.getUTCMonth() / 3) + 1} ${day.getUTCFullYear()}`;
  if (grain === "month") return show({ month: "short", year: "numeric" });
  if (grain === "hour" || (!grain && value.length > 10)) return show({ day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
  return show({ day: "numeric", month: "short", year: "numeric" });
}

export function format(value, column = {}, compact = false) {
  if (value === null || value === undefined || value === "") return column.role === "metric" ? "–" : "(empty)";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (column.type === "date" && typeof value === "string" && column.grain !== "weekday") return formatDate(value, column.grain);
  if (typeof value === "number") {
    if (column.format === "percent") return percent.format(value);
    if (column.format === "duration") {
      const s = Math.round(value);
      return `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, "0")}s`;
    }
    const text = compact && Math.abs(value) >= 10000 ? short.format(value) : full.format(value);
    return column.format === "currency" ? `$${text}` : text;
  }
  return String(value);
}

/* ---------------------------------------------------------------- chart data */
/** Rows of "category, series, value" -> one row per category with a value per series. */
export function pivotRows(result) {
  const series = result.series || [];
  const rows = new Map();
  for (const r of result.rows) {
    const key = JSON.stringify(r.d0);
    if (!rows.has(key)) rows.set(key, { d0: r.d0 });
    rows.get(key)[`s${series.indexOf(r.d1)}`] = r.m0;
  }
  return [...rows.values()];
}

/* ---------------------------------------------------------------- layout */
const overlaps = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

/** Keep the moved item where it was put, and push whatever it covers further down. */
export function settle(widgets, movedId) {
  const placed = widgets.filter((w) => w.id === movedId);
  const others = widgets.filter((w) => w.id !== movedId).sort((a, b) => a.y - b.y || a.x - b.x);
  for (const w of others) {
    const next = { ...w };
    for (let hit = placed.find((p) => overlaps(p, next)); hit; hit = placed.find((p) => overlaps(p, next))) next.y = hit.y + hit.h;
    placed.push(next);
  }
  const byId = Object.fromEntries(placed.map((w) => [w.id, w]));
  return widgets.map((w) => byId[w.id]);
}

export const bottomOf = (widgets) => widgets.reduce((y, w) => Math.max(y, w.y + w.h), 0);

/** The first free place, reading from the top left, for something of this size. */
export function freeSpot(widgets, { w, h }) {
  for (let y = 0; ; y += 1) {
    for (let x = 0; x + w <= COLUMNS; x += 1) {
      if (!widgets.some((o) => x < o.x + o.w && o.x < x + w && y < o.y + o.h && o.y < y + h)) return { x, y };
    }
  }
}

export const clampBox = ({ x, y, w, h }) => {
  const width = Math.min(COLUMNS, Math.max(2, w));
  return { x: Math.min(COLUMNS - width, Math.max(0, x)), y: Math.min(500, Math.max(0, y)), w: width, h: Math.min(40, Math.max(1, h)) };
};

/* ---------------------------------------------------------------- new widgets */
const SIZES = {
  scorecard: [3, 3], gauge: [4, 3], table: [6, 7], pivot: [6, 7], ctl_date: [3, 2], ctl_select: [3, 2], ctl_search: [3, 2],
  ctl_range: [3, 2], text: [6, 2], image: [3, 4], divider: [12, 1],
};

/** A new chart that already shows something, using the first fields that fit. */
export function newWidget(type, source, y) {
  const [w, h] = SIZES[type] || [6, 7];
  const widget = { id: uid(), type, title: "", x: 0, y, w, h };
  if (type === "text") return { ...widget, text: "Write your text here" };
  if (type === "image" || type === "divider") return widget;
  if (type === "ctl_date") return { ...widget, title: "Dates", date_range: { preset: "last_90" } };
  if (!source) return widget;
  const fields = source.fields.filter((f) => !f.hidden);
  const date = fields.find((f) => f.type === "date" && !f.formula);
  const texts = fields.filter((f) => f.type === "text" && !f.formula);
  const numbers = fields.filter((f) => f.type === "number");
  widget.source_id = source.id;
  if (type === "ctl_select" || type === "ctl_search") {
    const f = texts[0] || fields[0];
    return { ...widget, title: f.name, control_field: f.id };
  }
  if (type === "ctl_range") return { ...widget, title: numbers[0]?.name || "Range", control_field: numbers[0]?.id || null };
  const metric = (f) => (f ? { field: f.id, agg: f.formula ? null : f.agg } : { field: "*" });
  widget.metrics = [metric(numbers[0])];
  if (type === "scatter") widget.metrics = [metric(numbers[0]), metric(numbers[1] || numbers[0])];
  if (type === "table") widget.metrics = numbers.slice(0, 3).map(metric);
  if (date) widget.date_field = date.id;
  const main = texts[0] || date || fields[0];
  if (type === "line" || type === "area") widget.dimensions = [date ? { field: date.id, grain: "day" } : { field: main.id }];
  else if (type !== "scorecard" && type !== "gauge") widget.dimensions = [{ field: main.id }];
  if (type === "pivot") widget.breakdown = { field: (texts[1] || date || main).id, ...(texts[1] ? {} : { grain: "month" }) };
  if (["bar", "column", "donut", "treemap"].includes(type)) widget.cross_filter = true;
  return widget;
}
