import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CalendarClock, CalendarPlus } from "lucide-react";
import Loading from "../Loading";
import {
  adminExtendSubscription,
  adminUpdateUserPlan,
  getAdminSubscriptions,
} from "../../services/adminService";
import { PLAN_COLORS, PLAN_LABELS, PLAN_ORDER } from "../../utils/planColors";
import { formatPrice } from "../../utils/money";

const STATES = [
  { id: "all", label: "All" },
  { id: "expiring", label: "Expiring ≤ 7 days" },
  { id: "active", label: "Active paid" },
  { id: "expired", label: "Expired" },
  { id: "free", label: "Free" },
];

const STATE_BADGE = {
  active: "text-bg-success",
  expiring: "text-bg-warning",
  expired: "text-bg-danger",
  free: "text-bg-light border",
};

const fmtDate = (v) => (v ? new Date(v).toLocaleDateString() : "—");

/** Super admin: every subscription with expiry, value and quick actions. */
export default function SubscriptionsTab() {
  const [state, setState] = useState("all");
  const [plan, setPlan] = useState("all");
  const [search, setSearch] = useState("");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState(null);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let alive = true;
    const t = setTimeout(() => {
      getAdminSubscriptions({ state, plan, search })
        .then((d) => { if (alive) { setData(d); setError(""); } })
        .catch((e) => alive && setError(e.message));
    }, 250);
    return () => { alive = false; clearTimeout(t); };
  }, [state, plan, search, tick]);

  const act = async (fn, ok) => {
    setMsg(null);
    try { await fn(); setMsg({ ok: true, text: ok }); setTick((x) => x + 1); }
    catch (e) { setMsg({ ok: false, text: e.message }); }
  };

  const extend = (row) => {
    const days = window.prompt(`Extend ${row.email}'s ${row.plan_name} plan by how many days?`, "30");
    if (!days) return;
    act(() => adminExtendSubscription(row.id, Number(days)), `Extended ${row.email} by ${days} days.`);
  };

  const changePlan = (row, newPlan) => {
    if (newPlan === row.plan) return;
    if (!window.confirm(`Change ${row.email} to ${PLAN_LABELS[newPlan]}? Paid plans grant their credit allotment now.`)) return;
    act(() => adminUpdateUserPlan(row.id, newPlan, newPlan === "basic" ? "free" : "monthly"), `Plan changed to ${PLAN_LABELS[newPlan]}.`);
  };

  const counts = data?.counts || {};

  return (
    <section className="content-panel">
      <div className="panel-heading flex-wrap gap-2">
        <div>
          <h5><CalendarClock size={18} className="me-2" />Subscriptions ({data?.total ?? 0})</h5>
          <p>Who is on which plan, when it renews or expires, and its monthly value. Expiring plans are listed first.</p>
        </div>
        <div className="d-flex flex-wrap gap-2">
          <input className="form-control form-control-sm" style={{ width: 220 }} placeholder="Search name, email, company…"
            value={search} onChange={(e) => setSearch(e.target.value)} />
          <select className="form-select form-select-sm" style={{ width: "auto" }} value={plan} onChange={(e) => setPlan(e.target.value)} aria-label="Plan">
            <option value="all">All plans</option>
            {PLAN_ORDER.map((p) => <option key={p} value={p}>{PLAN_LABELS[p]}</option>)}
          </select>
        </div>
      </div>

      <div className="d-flex flex-wrap gap-2 mb-3">
        {STATES.map((s) => (
          <button key={s.id} type="button" onClick={() => setState(s.id)}
            className={`btn btn-sm ${state === s.id ? "btn-primary" : "btn-outline-secondary"}`}>
            {s.label}{s.id !== "all" && counts[s.id] != null ? ` (${counts[s.id]})` : ""}
          </button>
        ))}
      </div>

      {msg && <div className={`alert py-2 small ${msg.ok ? "alert-success" : "alert-danger"}`}>{msg.text}</div>}
      {error && <div className="alert alert-danger">{error}</div>}
      {!data && !error && <Loading label="Loading subscriptions..." />}

      {data && (
        <div className="table-responsive">
          <table className="table table-sm align-middle mb-0">
            <thead>
              <tr>
                <th>Customer</th><th>Plan</th><th>State</th><th>Billing</th><th>Started</th><th>Expires</th>
                <th className="text-end">Days left</th><th className="text-end">Monthly value</th>
                <th className="text-end">Credits left</th><th className="text-end">Actions</th>
              </tr>
            </thead>
            <tbody>
              {data.subscriptions.length === 0 && (
                <tr><td colSpan={10} className="text-center text-muted py-4">No subscriptions match.</td></tr>
              )}
              {data.subscriptions.map((r) => (
                <tr key={r.id}>
                  <td>
                    <Link to={`/admin/users/${r.id}`} className="fw-semibold text-decoration-none">{r.name || r.email}</Link>
                    <div className="small text-muted">{r.email}{r.company ? ` · ${r.company}` : ""}</div>
                  </td>
                  <td>
                    <span className="d-inline-block rounded-circle me-1" style={{ width: 8, height: 8, background: PLAN_COLORS[r.plan] }} />
                    {r.plan_name}
                  </td>
                  <td><span className={`badge ${STATE_BADGE[r.state]} text-capitalize`}>{r.state}</span></td>
                  <td className="text-capitalize small">{r.billing_cycle}</td>
                  <td className="small">{fmtDate(r.started_at)}</td>
                  <td className="small">{fmtDate(r.expires_at)}</td>
                  <td className={`text-end ${r.days_left != null && r.days_left <= 7 ? "text-danger fw-semibold" : ""}`}>{r.days_left ?? "—"}</td>
                  <td className="text-end">{r.monthly_value ? formatPrice(r.monthly_value, data.currency) : "—"}</td>
                  <td className="text-end">{r.credits_remaining.toLocaleString()}</td>
                  <td className="text-end">
                    <div className="d-inline-flex gap-1">
                      <select className="form-select form-select-sm" style={{ width: 130 }} value={r.plan} aria-label="Change plan"
                        onChange={(e) => changePlan(r, e.target.value)}>
                        {PLAN_ORDER.map((p) => <option key={p} value={p}>{PLAN_LABELS[p]}</option>)}
                      </select>
                      {r.plan !== "basic" && (
                        <button type="button" className="btn btn-sm btn-outline-primary" title="Extend" onClick={() => extend(r)}>
                          <CalendarPlus size={14} />
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
