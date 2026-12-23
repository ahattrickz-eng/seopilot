/**
 * Chart registry. To add a chart type, call registerChart() with a component that gets
 * { result, widget, colorOf, onPick, picked } and add its id to CHARTS in
 * backend/app/analytics/widgets.py. Menus, settings, sharing and export pick it up by themselves.
 */
import {
  AreaChart as AreaIcon, ArrowDownRight, ArrowRight, ArrowUpRight, BarChart3, BarChartHorizontal, Gauge, Grid3x3,
  Hash, LayoutGrid, LineChart as LineIcon, PieChart as PieIcon, ScatterChart as ScatterIcon, Table2,
} from "lucide-react";
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, LabelList, Legend, Line, LineChart, Pie, PieChart,
  ResponsiveContainer, Scatter, ScatterChart, Tooltip, Treemap, XAxis, YAxis, ZAxis,
} from "recharts";

import { format, pivotRows } from "./model";

// Eight hues in an order that stays readable with color blindness. "Other" is always gray.
export const PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
const GRAY = "#9aa1ad";
const BLUES = ["#eef5fe", "#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"];
const AXIS = { stroke: "#e5e7eb", tick: { fill: "#6b7280", fontSize: 11 }, tickLine: false };

/** Each series keeps its color while filters come and go. */
export function makeColors() {
  const known = new Map();
  return (name) => {
    if (name === "Other") return GRAY;
    if (!known.has(name)) known.set(name, known.size);
    return PALETTE[known.get(name) % PALETTE.length];
  };
}

const cut = (text, n) => (text.length > n ? `${text.slice(0, n - 1)}…` : text);
const dimension = (result) => result.columns.find((c) => c.role === "dimension");
const measures = (result) => result.columns.filter((c) => c.role === "metric");

function Tip({ active, payload, heading, rows }) {
  if (!active || !payload?.length) return null;
  const data = payload[0].payload;
  return (
    <div className="ins-tip">
      <strong>{heading(data)}</strong>
      {rows(data).filter((r) => r.value !== undefined).map((r) => (
        <div key={r.name}><i style={{ background: r.color }} /><span>{r.name}</span><b>{r.value}</b></div>
      ))}
    </div>
  );
}

/** Series to draw: one per breakdown value, or one per metric. */
function seriesOf(result, colorOf) {
  const metrics = measures(result);
  if (result.series?.length) {
    return {
      data: pivotRows(result),
      list: result.series.map((value, i) => ({ key: `s${i}`, name: format(value, result.columns[1]), color: colorOf(String(value)), column: metrics[0] })),
    };
  }
  return {
    data: result.rows,
    list: metrics.map((m) => ({ key: m.key, name: m.name, color: colorOf(m.key), column: m })),
  };
}

const tipFor = (result, list) => (
  <Tooltip
    isAnimationActive={false}
    cursor={{ fill: "rgba(17,24,39,.04)", stroke: "#cbd0d8" }}
    content={<Tip
      heading={(d) => format(d.d0, dimension(result))}
      rows={(d) => list.map((s) => ({ name: s.name, color: s.color, value: d[s.key] == null ? undefined : format(d[s.key], s.column) }))}
    />}
  />
);
const legendFor = (list) => list.length > 1 && (
  <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 12 }} formatter={(text) => <span style={{ color: "#4b5563" }}>{cut(String(text), 28)}</span>} />
);

function TimeChart({ result, colorOf, filled }) {
  const { data, list } = seriesOf(result, colorOf);
  const dim = dimension(result);
  const Chart = filled ? AreaChart : LineChart;
  const stacked = filled && Boolean(result.series?.length);
  const dots = data.filter((d) => list.some((s) => d[s.key] != null)).length <= 20;
  return (
    <ResponsiveContainer>
      <Chart data={data} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
        <CartesianGrid stroke="#eef0f4" vertical={false} />
        <XAxis dataKey="d0" {...AXIS} minTickGap={28} tickFormatter={(v) => cut(format(v, dim), 16)} />
        <YAxis {...AXIS} axisLine={false} width={52} tickFormatter={(v) => format(v, list[0].column, true)} />
        {tipFor(result, list)}
        {legendFor(list)}
        {list.map((s) => filled ? (
          <Area key={s.key} dataKey={s.key} name={s.name} stroke={s.color} strokeWidth={2} fill={s.color} fillOpacity={stacked ? 0.55 : 0.14}
            stackId={stacked ? "all" : undefined} connectNulls isAnimationActive={false} dot={dots && !stacked ? { r: 4, fill: s.color, stroke: "#fff", strokeWidth: 2 } : false} />
        ) : (
          <Line key={s.key} dataKey={s.key} name={s.name} stroke={s.color} strokeWidth={2} connectNulls isAnimationActive={false}
            dot={dots ? { r: 4, fill: s.color, stroke: "#fff", strokeWidth: 2 } : false} activeDot={{ r: 5 }} />
        ))}
      </Chart>
    </ResponsiveContainer>
  );
}

function BarsChart({ result, widget, colorOf, onPick, picked, horizontal }) {
  const { data, list } = seriesOf(result, colorOf);
  const dim = dimension(result);
  const stacked = Boolean(result.series?.length) && widget.stacked !== false;
  const pick = onPick ? (bar) => onPick((bar.payload || bar).d0) : undefined;
  const category = (
    horizontal
      ? <YAxis type="category" dataKey="d0" {...AXIS} width={130} interval={0} tickFormatter={(v) => cut(format(v, dim), 20)} />
      : <XAxis dataKey="d0" {...AXIS} minTickGap={6} tickFormatter={(v) => cut(format(v, dim), 14)} />
  );
  const amount = (
    horizontal
      ? <XAxis type="number" {...AXIS} axisLine={false} tickFormatter={(v) => format(v, list[0].column, true)} />
      : <YAxis {...AXIS} axisLine={false} width={52} tickFormatter={(v) => format(v, list[0].column, true)} />
  );
  return (
    <ResponsiveContainer>
      <BarChart data={data} layout={horizontal ? "vertical" : "horizontal"} margin={{ top: 14, right: horizontal ? 44 : 12, bottom: 0, left: 0 }} barGap={2}>
        <CartesianGrid stroke="#eef0f4" vertical={Boolean(horizontal)} horizontal={!horizontal} />
        {horizontal ? amount : category}
        {horizontal ? category : amount}
        {tipFor(result, list)}
        {legendFor(list)}
        {list.map((s, i) => (
          <Bar key={s.key} dataKey={s.key} name={s.name} fill={s.color} maxBarSize={24} isAnimationActive={false}
            stackId={stacked ? "all" : undefined} stroke="#fff" strokeWidth={stacked ? 2 : 0}
            radius={!stacked || i === list.length - 1 ? (horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0]) : 0}
            onClick={pick} cursor={pick ? "pointer" : undefined}>
            {picked && data.map((d) => <Cell key={String(d.d0)} fillOpacity={d.d0 === picked.value ? 1 : 0.3} />)}
            {widget.show_labels && list.length === 1 && (
              <LabelList dataKey={s.key} position={horizontal ? "right" : "top"} formatter={(v) => format(v, s.column, true)} style={{ fill: "#4b5563", fontSize: 11 }} />
            )}
          </Bar>
        ))}
      </BarChart>
    </ResponsiveContainer>
  );
}

function Donut({ result, colorOf, onPick, picked }) {
  const dim = dimension(result);
  const metric = measures(result)[0];
  const rows = result.rows.filter((r) => r.m0 > 0);
  const total = rows.reduce((sum, r) => sum + r.m0, 0);
  const color = (r) => (r.rest ? GRAY : colorOf(String(r.d0)));
  return (
    <div className="ins-donut">
      <div>
        <ResponsiveContainer>
          <PieChart>
            <Pie data={rows} dataKey="m0" nameKey="d0" innerRadius="62%" outerRadius="95%" paddingAngle={rows.length > 1 ? 1.5 : 0} stroke="none" isAnimationActive={false}
              onClick={onPick ? (slice) => !slice.payload.rest && onPick(slice.payload.d0) : undefined} cursor={onPick ? "pointer" : undefined}>
              {rows.map((r) => <Cell key={String(r.d0)} fill={color(r)} fillOpacity={!picked || r.d0 === picked.value ? 1 : 0.3} />)}
            </Pie>
            <Tooltip isAnimationActive={false} content={<Tip heading={(d) => format(d.d0, dim)} rows={(d) => [{ name: metric.name, color: color(d), value: format(d.m0, metric) }]} />} />
          </PieChart>
        </ResponsiveContainer>
      </div>
      <ul>
        {rows.map((r) => (
          <li key={String(r.d0)}>
            <i style={{ background: color(r) }} />
            <span title={format(r.d0, dim)}>{format(r.d0, dim)}</span>
            <b>{total ? `${((r.m0 / total) * 100).toFixed(1)}%` : "–"}</b>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Tile({ x, y, width, height, name, shown, depth, onPick, raw, rest, dim: faded }) {
  if (depth !== 1 || width <= 0 || height <= 0) return null;
  const letters = Math.floor((width - 14) / 7);
  return (
    <g onClick={onPick && !rest ? () => onPick(raw) : undefined} style={{ cursor: onPick && !rest ? "pointer" : undefined }}>
      <rect x={x + 1} y={y + 1} width={Math.max(0, width - 2)} height={Math.max(0, height - 2)} rx={3} fill={rest ? "#6b7280" : "#2370cd"} fillOpacity={faded ? 0.35 : 1} />
      {letters > 3 && height > 22 && <text x={x + 8} y={y + 17} fill="#fff" stroke="none" fontSize={12} fontWeight={600}>{cut(String(name), letters)}</text>}
      {letters > 3 && height > 40 && <text x={x + 8} y={y + 33} fill="#fff" stroke="none" fontSize={11}>{cut(shown, letters)}</text>}
    </g>
  );
}

function TreeChart({ result, onPick, picked }) {
  const dim = dimension(result);
  const metric = measures(result)[0];
  const data = result.rows.filter((r) => r.m0 > 0).map((r) => ({
    name: format(r.d0, dim), size: r.m0, shown: format(r.m0, metric), raw: r.d0, rest: Boolean(r.rest), dim: Boolean(picked) && picked.value !== r.d0,
  }));
  return (
    <ResponsiveContainer>
      <Treemap data={data} dataKey="size" isAnimationActive={false} content={<Tile onPick={onPick} />}>
        <Tooltip isAnimationActive={false} content={<Tip heading={(d) => d.name} rows={(d) => [{ name: metric.name, color: "#2370cd", value: d.shown }]} />} />
      </Treemap>
    </ResponsiveContainer>
  );
}

function Dots({ result }) {
  const dim = dimension(result);
  const [x, y, z] = measures(result);
  const data = result.rows.filter((r) => r.m0 != null && r.m1 != null);
  const axisName = { fill: "#6b7280", fontSize: 11 };
  return (
    <ResponsiveContainer>
      <ScatterChart margin={{ top: 8, right: 16, bottom: 18, left: 8 }}>
        <CartesianGrid stroke="#eef0f4" />
        <XAxis type="number" dataKey="m0" {...AXIS} tickFormatter={(v) => format(v, x, true)} label={{ value: cut(x.name, 40), position: "insideBottom", offset: -8, style: axisName }} />
        <YAxis type="number" dataKey="m1" {...AXIS} width={60} tickFormatter={(v) => format(v, y, true)} label={{ value: cut(y.name, 30), angle: -90, position: "insideLeft", style: { ...axisName, textAnchor: "middle" } }} />
        {z && <ZAxis type="number" dataKey="m2" range={[64, 500]} />}
        <Tooltip isAnimationActive={false} cursor={{ stroke: "#cbd0d8" }} content={<Tip heading={(d) => format(d.d0, dim)} rows={(d) => [x, y, z].filter(Boolean).map((m) => ({ name: m.name, color: PALETTE[0], value: format(d[m.key], m) }))} />} />
        <Scatter data={data} fill={PALETTE[0]} fillOpacity={0.75} stroke="#fff" strokeWidth={1.5} isAnimationActive={false} />
      </ScatterChart>
    </ResponsiveContainer>
  );
}

function Change({ now, before, column, goodWhen }) {
  if (now == null || before == null) return <small className="ins-change">No data in the period before</small>;
  const diff = now - before;
  const up = diff > 0;
  const size = before === 0 ? format(Math.abs(diff), column, true) : `${Math.abs((diff / before) * 100).toFixed(1)}%`;
  const flat = diff === 0 || size === "0.0%";
  const Icon = flat ? ArrowRight : up ? ArrowUpRight : ArrowDownRight;
  const tone = flat ? "" : up === (goodWhen !== "down") ? "good" : "bad";
  return <small className={`ins-change ${tone}`}><Icon size={14} aria-hidden="true" />{flat ? "No change" : `${up ? "Up" : "Down"} ${size}`} from {format(before, column, true)}</small>;
}

function Scorecard({ result, widget }) {
  return (
    <div className="ins-scores">
      {measures(result).map((m) => (
        <div key={m.key}>
          {(measures(result).length > 1 || !widget.title) && <span>{m.name}</span>}
          <strong>{format(result.totals[m.key], m, true)}</strong>
          {result.previous && <Change now={result.totals[m.key]} before={result.previous.totals[m.key]} column={m} goodWhen={widget.good_when} />}
        </div>
      ))}
    </div>
  );
}

function Progress({ result, widget }) {
  const metric = measures(result)[0];
  const value = result.totals.m0;
  const target = Number(widget.target) || 0;
  const share = target > 0 && value != null ? value / target : null;
  return (
    <div className="ins-gauge">
      <strong>{format(value, metric, true)}</strong>
      <div role="meter" aria-label={widget.title || metric.name} aria-valuemin={0} aria-valuemax={target || 100} aria-valuenow={value ?? 0}>
        <i style={{ width: `${Math.min(100, Math.max(0, (share || 0) * 100))}%` }} />
      </div>
      <small>{target > 0 ? `${share == null ? "–" : `${(share * 100).toFixed(0)}%`} of the target of ${format(target, metric)}` : "Set a target in the chart settings"}</small>
    </div>
  );
}

/** The table chart, and the "show as table" view of every other chart. */
export function DataTable({ result, totals = false }) {
  return (
    <div className="ins-table" tabIndex={0} role="region" aria-label="Table, scroll for more">
      <table>
        <thead><tr>{result.columns.map((c) => <th key={c.key} scope="col" className={c.role === "metric" ? "num" : ""}>{c.name}</th>)}</tr></thead>
        <tbody>
          {result.rows.map((r, i) => (
            <tr key={i}>{result.columns.map((c) => <td key={c.key} className={c.role === "metric" ? "num" : ""}>{format(r[c.key], c)}</td>)}</tr>
          ))}
        </tbody>
        {totals && result.rows.length > 0 && measures(result).length > 0 && (
          <tfoot><tr>{result.columns.map((c, i) => <td key={c.key} className={c.role === "metric" ? "num" : ""}>{c.role === "metric" ? format(result.totals[c.key], c) : i === 0 ? "Total" : ""}</td>)}</tr></tfoot>
        )}
      </table>
      {result.truncated && <p>Showing the first rows of {result.total_rows.toLocaleString()}. Export the chart to get all of them.</p>}
    </div>
  );
}

function Pivot({ result }) {
  const rows = pivotRows(result);
  const [head, across, metric] = result.columns;
  const values = result.rows.map((r) => r.m0).filter((v) => typeof v === "number");
  const low = Math.min(0, ...values);
  const high = Math.max(...values, 0);
  const shade = (v) => {
    if (typeof v !== "number" || high === low) return undefined;
    const step = Math.min(BLUES.length - 1, Math.floor(((v - low) / (high - low)) * BLUES.length));
    return { background: BLUES[step], color: step >= 4 ? "#fff" : "#111827" };
  };
  return (
    <div className="ins-table ins-pivot" tabIndex={0} role="region" aria-label="Table, scroll for more">
      <table>
        <thead><tr><th scope="col">{head.name} / {across.name}</th>{result.series.map((s) => <th key={String(s)} scope="col" className="num">{format(s, across)}</th>)}</tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={String(r.d0)}><th scope="row">{format(r.d0, head)}</th>{result.series.map((s, i) => <td key={String(s)} className="num" style={shade(r[`s${i}`])}>{format(r[`s${i}`], metric)}</td>)}</tr>
        ))}</tbody>
      </table>
    </div>
  );
}

export const CHARTS = {};
export const registerChart = (id, chart) => { CHARTS[id] = chart; };

// "uses" tells the settings panel which choices to offer
registerChart("scorecard", { name: "Scorecard", icon: Hash, component: Scorecard, uses: { metrics: 4, compare: true } });
registerChart("line", { name: "Line", icon: LineIcon, component: (p) => <TimeChart {...p} />, uses: { dimensions: 1, metrics: 5, breakdown: true } });
registerChart("area", { name: "Area", icon: AreaIcon, component: (p) => <TimeChart {...p} filled />, uses: { dimensions: 1, metrics: 5, breakdown: true } });
registerChart("column", { name: "Columns", icon: BarChart3, component: (p) => <BarsChart {...p} />, uses: { dimensions: 1, metrics: 5, breakdown: true, cross: true, labels: true, stack: true } });
registerChart("bar", { name: "Bars", icon: BarChartHorizontal, component: (p) => <BarsChart {...p} horizontal />, uses: { dimensions: 1, metrics: 5, breakdown: true, cross: true, labels: true, stack: true } });
registerChart("donut", { name: "Donut", icon: PieIcon, component: Donut, uses: { dimensions: 1, metrics: 1, cross: true } });
registerChart("treemap", { name: "Treemap", icon: LayoutGrid, component: TreeChart, uses: { dimensions: 1, metrics: 1, cross: true } });
registerChart("scatter", { name: "Scatter", icon: ScatterIcon, component: Dots, uses: { dimensions: 1, metrics: 3 } });
registerChart("table", { name: "Table", icon: Table2, component: ({ result }) => <DataTable result={result} totals />, uses: { dimensions: 8, metrics: 12 } });
registerChart("pivot", { name: "Pivot table", icon: Grid3x3, component: Pivot, uses: { dimensions: 1, metrics: 1, breakdown: true } });
registerChart("gauge", { name: "Progress to target", icon: Gauge, component: Progress, uses: { metrics: 1, target: true } });
