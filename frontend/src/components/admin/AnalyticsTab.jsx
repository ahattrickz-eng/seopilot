import { useEffect, useState } from "react";
import {
  Activity, AlertTriangle, Coins, CreditCard, Gauge, Sparkles, TrendingDown, TrendingUp, UserCheck, Users,
} from "lucide-react";
import {
  Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import Loading from "../Loading";
import StatCard from "../StatCard";
import { getAdminAnalytics } from "../../services/adminService";
import { CHART, PLAN_COLORS, PLAN_LABELS, PLAN_ORDER } from "../../utils/planColors";
import { formatPrice } from "../../utils/money";

const RANGES = [
  { days: 7, label: "7 days" },
  { days: 30, label: "30 days" },
  { days: 90, label: "90 days" },
  { days: 365, label: "12 months" },
];

const num = (v) => Number(v || 0).toLocaleString();
const shortDate = (d) => {
  const dt = new Date(`${d}T00:00:00`);
  return dt.toLocaleDateString(undefined, { day: "numeric", month: "short" });
};

function ChartCard({ title, subtitle, children, height = 260 }) {
  return (
    <section className="content-panel h-100">
      <div className="panel-heading"><div><h5>{title}</h5>{subtitle && <p>{subtitle}</p>}</div></div>
      <div style={{ width: "100%", height }}>{children}</div>
    </section>
  );
}

const tooltipStyle = { borderRadius: 8, border: "1px solid #e4e7ec", fontSize: 12 };

/** Super admin analytics: customers, credits by plan, revenue estimate, usage trends, funnel. */
export default function AnalyticsTab() {
  const [days, setDays] = useState(30);
  const [custom, setCustom] = useState({ from: "", to: "" });
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [showTable, setShowTable] = useState(false);

  useEffect(() => {
    let alive = true;
    const params = custom.from && custom.to ? { date_from: custom.from, date_to: custom.to } : { days };
    setData(null);
    getAdminAnalytics(params)
      .then((d) => { if (alive) { setData(d); setError(""); } })
      .catch((e) => alive && setError(e.message));
    return () => { alive = false; };
  }, [days, custom.from, custom.to]);

  const k = data?.kpis || {};
  const cur = data?.currency || "USD";
  const series = (data?.series || []).map((r) => ({ ...r, label: shortDate(r.date) }));
  const growth = k.growth_pct;

  return (
    <div>
      {/* Filters: one row above everything */}
      <div className="d-flex flex-wrap align-items-center gap-2 mb-3">
        <div className="btn-group btn-group-sm" role="group" aria-label="Date range">
          {RANGES.map((r) => (
            <button key={r.days} type="button"
              className={`btn ${!custom.from && days === r.days ? "btn-primary" : "btn-outline-secondary"}`}
              onClick={() => { setCustom({ from: "", to: "" }); setDays(r.days); }}>
              {r.label}
            </button>
          ))}
        </div>
        <span className="text-muted small ms-md-2">or</span>
        <input type="date" className="form-control form-control-sm" style={{ width: 150 }} aria-label="From date"
          value={custom.from} onChange={(e) => setCustom((c) => ({ ...c, from: e.target.value }))} />
        <input type="date" className="form-control form-control-sm" style={{ width: 150 }} aria-label="To date"
          value={custom.to} onChange={(e) => setCustom((c) => ({ ...c, to: e.target.value }))} />
        {data && <span className="text-muted small ms-auto">{data.range.from} → {data.range.to}</span>}
      </div>

      {error && <div className="alert alert-danger">{error}</div>}
      {!data && !error && <Loading label="Crunching analytics..." />}

      {data && (
        <>
          <div className="stats-grid mb-3">
            <StatCard label="Total customers" value={num(k.total_customers)} icon={Users}
              note={`${num(k.active_last_30_days)} active in last 30 days`} />
            <StatCard label="New customers" value={num(k.new_customers)}
              icon={growth != null && growth < 0 ? TrendingDown : TrendingUp}
              note={growth == null ? `Previous period: ${num(k.new_customers_prev)}` : `${growth > 0 ? "+" : ""}${growth}% vs previous period`} />
            <StatCard label="Paid customers" value={num(k.paid_customers)} icon={UserCheck}
              note={`${num(k.free_customers)} free · ${num(k.expired_subscriptions)} expired`} />
            <StatCard label="Revenue (MRR, estimate)" value={formatPrice(k.mrr_estimate, cur)} icon={CreditCard}
              note={`ARR ≈ ${formatPrice(k.arr_estimate, cur)} at current prices`} />
            <StatCard label="Credits used" value={num(k.credits_used_in_range)} icon={Coins}
              note={`${num(k.ai_requests_in_range)} AI requests in range`} />
            <StatCard label="SEO audits" value={num(k.audits_in_range)} icon={Gauge}
              note={k.avg_seo_score != null ? `Average score ${k.avg_seo_score}` : "No audits in range"} />
            <StatCard label="Expiring in 7 days" value={num(k.expiring_in_7_days)} icon={AlertTriangle}
              note="Paid plans about to lapse" />
            <StatCard label="Pending sign-ups" value={num(k.pending_registrations)} icon={Activity}
              note={`${num(k.verified_customers)} verified customers`} />
          </div>

          {/* Credits by subscription plan */}
          <section className="content-panel mb-3">
            <div className="panel-heading">
              <div>
                <h5>Credits by subscription plan</h5>
                <p>How many credits each plan was given, has used and still holds. Allotment = credits a customer gets per billing cycle.</p>
              </div>
            </div>
            <div className="table-responsive">
              <table className="table table-sm align-middle mb-0">
                <thead>
                  <tr>
                    <th>Plan</th><th className="text-end">Customers</th><th className="text-end">Allotment / cycle</th>
                    <th className="text-end">Issued</th><th className="text-end">Used (all time)</th>
                    <th className="text-end">Used in range</th><th className="text-end">Remaining</th>
                    <th style={{ minWidth: 160 }}>Utilisation</th>
                  </tr>
                </thead>
                <tbody>
                  {data.credits_by_plan.map((p) => (
                    <tr key={p.plan}>
                      <td>
                        <span className="d-inline-block rounded-circle me-2" style={{ width: 10, height: 10, background: PLAN_COLORS[p.plan] }} />
                        {p.plan_name}
                      </td>
                      <td className="text-end">{num(p.customers)}</td>
                      <td className="text-end">{num(p.allotment_per_cycle)}</td>
                      <td className="text-end">{num(p.issued)}</td>
                      <td className="text-end">{num(p.used)}</td>
                      <td className="text-end fw-semibold">{num(p.used_in_range)}</td>
                      <td className="text-end">{num(p.remaining)}</td>
                      <td>
                        <div className="d-flex align-items-center gap-2">
                          <div className="flex-grow-1 rounded-pill" style={{ height: 6, background: "#eef0f4" }}>
                            <div className="rounded-pill" style={{ height: 6, width: `${Math.min(100, p.utilisation_pct)}%`, background: PLAN_COLORS[p.plan] }} />
                          </div>
                          <span className="small text-muted" style={{ width: 44 }}>{p.utilisation_pct}%</span>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <div className="row g-3 mb-3">
            <div className="col-12 col-xl-6">
              <ChartCard title="Credits used per day, by plan" subtitle="Completed AI usage only (refunds excluded).">
                <ResponsiveContainer>
                  <BarChart data={series} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
                    <CartesianGrid stroke={CHART.grid} vertical={false} />
                    <XAxis dataKey="label" tick={{ fontSize: 11, fill: CHART.axis }} tickLine={false} axisLine={false} minTickGap={16} />
                    <YAxis tick={{ fontSize: 11, fill: CHART.axis }} tickLine={false} axisLine={false} allowDecimals={false} />
                    <Tooltip contentStyle={tooltipStyle} cursor={{ fill: "rgba(88,86,232,0.06)" }} />
                    <Legend iconType="circle" wrapperStyle={{ fontSize: 12, color: CHART.text }} />
                    {PLAN_ORDER.map((p, idx) => (
                      <Bar key={p} dataKey={`credits_${p}`} name={PLAN_LABELS[p]} stackId="c" fill={PLAN_COLORS[p]}
                        stroke="#fff" strokeWidth={2} maxBarSize={28}
                        radius={idx === PLAN_ORDER.length - 1 ? [4, 4, 0, 0] : [0, 0, 0, 0]} />
                    ))}
                  </BarChart>
                </ResponsiveContainer>
              </ChartCard>
            </div>
            <div className="col-12 col-xl-6">
              <ChartCard title="New registrations per day">
                <ResponsiveContainer>
                  <BarChart data={series} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
                    <CartesianGrid stroke={CHART.grid} vertical={false} />
                    <XAxis dataKey="label" tick={{ fontSize: 11, fill: CHART.axis }} tickLine={false} axisLine={false} minTickGap={16} />
                    <YAxis tick={{ fontSize: 11, fill: CHART.axis }} tickLine={false} axisLine={false} allowDecimals={false} />
                    <Tooltip contentStyle={tooltipStyle} cursor={{ fill: "rgba(88,86,232,0.06)" }} />
                    <Bar dataKey="registrations" name="Registrations" fill={CHART.single} radius={[4, 4, 0, 0]} maxBarSize={28} />
                  </BarChart>
                </ResponsiveContainer>
              </ChartCard>
            </div>
            <div className="col-12 col-xl-6">
              <ChartCard title="SEO audits per day">
                <ResponsiveContainer>
                  <BarChart data={series} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
                    <CartesianGrid stroke={CHART.grid} vertical={false} />
                    <XAxis dataKey="label" tick={{ fontSize: 11, fill: CHART.axis }} tickLine={false} axisLine={false} minTickGap={16} />
                    <YAxis tick={{ fontSize: 11, fill: CHART.axis }} tickLine={false} axisLine={false} allowDecimals={false} />
                    <Tooltip contentStyle={tooltipStyle} cursor={{ fill: "rgba(88,86,232,0.06)" }} />
                    <Bar dataKey="audits" name="Audits" fill={CHART.single} radius={[4, 4, 0, 0]} maxBarSize={28} />
                  </BarChart>
                </ResponsiveContainer>
              </ChartCard>
            </div>
            <div className="col-12 col-xl-6">
              <ChartCard title="Customer funnel" subtitle="All-time: where customers drop off.">
                <ResponsiveContainer>
                  <BarChart data={data.funnel} layout="vertical" margin={{ top: 4, right: 40, left: 24, bottom: 0 }}>
                    <CartesianGrid stroke={CHART.grid} horizontal={false} />
                    <XAxis type="number" tick={{ fontSize: 11, fill: CHART.axis }} tickLine={false} axisLine={false} allowDecimals={false} />
                    <YAxis type="category" dataKey="stage" width={120} tick={{ fontSize: 12, fill: CHART.text }} tickLine={false} axisLine={false} />
                    <Tooltip contentStyle={tooltipStyle} cursor={{ fill: "rgba(88,86,232,0.06)" }} />
                    <Bar dataKey="count" name="Customers" fill={CHART.single} radius={[0, 4, 4, 0]} maxBarSize={22}
                      label={{ position: "right", fontSize: 11, fill: CHART.text }} />
                  </BarChart>
                </ResponsiveContainer>
              </ChartCard>
            </div>
          </div>

          <div className="row g-3 mb-3">
            <div className="col-12 col-xl-6">
              <section className="content-panel h-100">
                <div className="panel-heading"><div><h5>Top customers by credits used</h5><p>In the selected range.</p></div></div>
                {data.top_customers.length === 0 ? <p className="text-muted small mb-0">No AI usage in this range.</p> : (
                  <div className="table-responsive">
                    <table className="table table-sm align-middle mb-0">
                      <thead><tr><th>Customer</th><th>Plan</th><th className="text-end">Used</th><th className="text-end">Left</th></tr></thead>
                      <tbody>
                        {data.top_customers.map((c) => (
                          <tr key={c.id}>
                            <td><div className="fw-semibold">{c.name}</div><div className="small text-muted">{c.email}</div></td>
                            <td>{PLAN_LABELS[c.plan]}</td>
                            <td className="text-end fw-semibold">{num(c.used_in_range)}</td>
                            <td className="text-end">{num(c.remaining)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            </div>
            <div className="col-12 col-xl-6">
              <section className="content-panel h-100">
                <div className="panel-heading"><div><h5>Low credit balance</h5><p>Paid customers at or below 10% of their plan allotment: candidates for a top-up.</p></div></div>
                {data.low_balance.length === 0 ? <p className="text-muted small mb-0">Nobody is running low.</p> : (
                  <div className="table-responsive">
                    <table className="table table-sm align-middle mb-0">
                      <thead><tr><th>Customer</th><th>Plan</th><th className="text-end">Left</th><th className="text-end">Allotment</th></tr></thead>
                      <tbody>
                        {data.low_balance.map((c) => (
                          <tr key={c.id}>
                            <td><div className="fw-semibold">{c.name}</div><div className="small text-muted">{c.email}</div></td>
                            <td>{PLAN_LABELS[c.plan]}</td>
                            <td className="text-end text-danger fw-semibold">{num(c.remaining)}</td>
                            <td className="text-end">{num(c.allotment)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            </div>
          </div>

          <div className="row g-3">
            <div className="col-12 col-xl-7">
              <section className="content-panel h-100">
                <div className="panel-heading"><div><h5><Sparkles size={16} className="me-1" />AI usage by feature</h5><p>Requests and credits per AI feature in the range.</p></div></div>
                {data.ai_by_operation.length === 0 ? <p className="text-muted small mb-0">No AI usage in this range.</p> : (
                  <div className="table-responsive">
                    <table className="table table-sm align-middle mb-0">
                      <thead><tr><th>Feature</th><th>Source</th><th className="text-end">Requests</th><th className="text-end">Credits</th></tr></thead>
                      <tbody>
                        {data.ai_by_operation.map((o) => (
                          <tr key={`${o.operation}-${o.source}`}>
                            <td>{o.operation}</td><td className="text-capitalize">{o.source}</td>
                            <td className="text-end">{num(o.requests)}</td><td className="text-end fw-semibold">{num(o.credits)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            </div>
            <div className="col-12 col-xl-5">
              <section className="content-panel h-100">
                <div className="panel-heading"><div><h5>Audit grades & crawl results</h5><p>In the selected range.</p></div></div>
                <div className="d-flex flex-wrap gap-2 mb-3">
                  {data.grade_distribution.length === 0 && <span className="text-muted small">No audits.</span>}
                  {data.grade_distribution.map((g) => (
                    <span key={g.grade} className="badge text-bg-light border fw-normal">{g.grade}: <strong>{g.count}</strong></span>
                  ))}
                </div>
                <div className="d-flex flex-wrap gap-2">
                  {data.crawl_status.length === 0 && <span className="text-muted small">No crawls.</span>}
                  {data.crawl_status.map((s) => (
                    <span key={s.status} className="badge text-bg-light border fw-normal text-capitalize">{s.status}: <strong>{s.count}</strong></span>
                  ))}
                </div>
              </section>
            </div>
          </div>

          {/* Accessible table view of the daily series */}
          <div className="mt-3">
            <button type="button" className="btn btn-sm btn-link px-0" onClick={() => setShowTable((s) => !s)}>
              {showTable ? "Hide" : "Show"} daily data as a table
            </button>
            {showTable && (
              <div className="table-responsive mt-2" style={{ maxHeight: 360 }}>
                <table className="table table-sm mb-0">
                  <thead><tr><th>Date</th><th className="text-end">Registrations</th><th className="text-end">Audits</th>
                    <th className="text-end">AI requests</th><th className="text-end">Credits used</th>
                    {PLAN_ORDER.map((p) => <th key={p} className="text-end">{PLAN_LABELS[p]}</th>)}</tr></thead>
                  <tbody>
                    {series.map((r) => (
                      <tr key={r.date}><td>{r.date}</td><td className="text-end">{r.registrations}</td><td className="text-end">{r.audits}</td>
                        <td className="text-end">{r.ai_requests}</td><td className="text-end">{r.credits_used}</td>
                        {PLAN_ORDER.map((p) => <td key={p} className="text-end">{r[`credits_${p}`]}</td>)}</tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
