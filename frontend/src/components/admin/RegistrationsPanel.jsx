import { useEffect, useState } from "react";
import { Building2, CalendarPlus, Globe, UserPlus, Users } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import StatCard from "../StatCard";
import { getAdminRegistrations } from "../../services/adminService";

const fmtDay = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });

function ChartTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const { date, count } = payload[0].payload;
  return (
    <div style={{ background: "#fff", border: "1px solid #e5e9f2", borderRadius: 10, padding: "8px 12px", boxShadow: "0 8px 20px #1a2b4b14", fontSize: 12 }}>
      <div style={{ color: "#8a95a8" }}>{fmtDay(date)}</div>
      <strong style={{ color: "#172033", fontSize: 14 }}>{count} new {count === 1 ? "user" : "users"}</strong>
    </div>
  );
}

/** "How many people registered" block for the Overview tab. */
export default function RegistrationsPanel({ refreshKey }) {
  const [data, setData] = useState(null);
  const [days, setDays] = useState(30);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    getAdminRegistrations(days)
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(e.message));
    return () => { alive = false; };
  }, [days, refreshKey]);

  if (error) return <div className="alert alert-warning">{error}</div>;
  if (!data) return null;

  return (
    <section className="content-panel mb-3">
      <div className="panel-heading flex-wrap gap-2">
        <div>
          <h5>Registrations</h5>
          <p>Who signed up, when, and how many of them added a website.</p>
        </div>
      </div>

      <div className="stats-grid mb-3">
        <StatCard label="Total Registered" value={data.total_registered} icon={Users}
          note={`Today: ${data.registered_today} · Pending sign-ups: ${data.pending_registrations}`} />
        <StatCard label="New in Last 7 Days" value={data.registered_last_7_days} icon={UserPlus} tone="purple"
          note={`Last 30 days: ${data.registered_last_30_days}`} />
        <StatCard label="Users With Websites" value={data.users_with_websites} icon={Globe} tone="green"
          note={`${data.users_without_websites} have not added a website yet`} />
        <StatCard label="Companies" value={data.total_companies} icon={Building2} tone="orange"
          note="Distinct company names" />
      </div>

      <div className="d-flex justify-content-between align-items-center mb-2">
        <strong style={{ fontSize: 13 }}>
          <CalendarPlus size={14} className="me-1" style={{ color: "#5856e8" }} />
          New registrations per day
        </strong>
        <select className="form-select form-select-sm" style={{ width: "auto" }} value={days}
          onChange={(e) => setDays(Number(e.target.value))} aria-label="Time range">
          <option value={7}>Last 7 days</option>
          <option value={30}>Last 30 days</option>
          <option value={90}>Last 90 days</option>
        </select>
      </div>

      <div style={{ width: "100%", height: 220 }}>
        <ResponsiveContainer>
          <BarChart data={data.by_day} margin={{ top: 6, right: 6, left: -18, bottom: 0 }} barCategoryGap="22%">
            <CartesianGrid vertical={false} stroke="#eef1f6" />
            <XAxis dataKey="date" tickFormatter={fmtDay} tick={{ fontSize: 11, fill: "#8a95a8" }}
              axisLine={{ stroke: "#e5e9f2" }} tickLine={false} minTickGap={18} />
            <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#8a95a8" }} axisLine={false} tickLine={false} />
            <Tooltip content={<ChartTooltip />} cursor={{ fill: "#5856e80f" }} />
            <Bar dataKey="count" fill="#5856e8" radius={[4, 4, 0, 0]} maxBarSize={22} />
          </BarChart>
        </ResponsiveContainer>
      </div>

      <details className="mt-2">
        <summary style={{ fontSize: 12, color: "#5856e8", cursor: "pointer" }}>Show as table</summary>
        <table className="table table-sm issue-table mt-2 mb-0">
          <thead><tr><th>Date</th><th>New users</th></tr></thead>
          <tbody>
            {data.by_day.filter((d) => d.count > 0).map((d) => (
              <tr key={d.date}><td>{fmtDay(d.date)}</td><td>{d.count}</td></tr>
            ))}
            {!data.by_day.some((d) => d.count > 0) && (
              <tr><td colSpan="2" className="text-muted">No registrations in this period</td></tr>
            )}
          </tbody>
        </table>
      </details>
    </section>
  );
}
