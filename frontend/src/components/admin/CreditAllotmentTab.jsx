import { useEffect, useState } from "react";
import { Coins, Eye, History, Send } from "lucide-react";
import {
  adminCreditAllotment,
  getAdminAllotmentHistory,
  getSubscriptionPlansForAdmin,
} from "../../services/adminService";
import { PLAN_COLORS, PLAN_LABELS, PLAN_ORDER } from "../../utils/planColors";

const MODES = [
  { id: "plan_default", title: "Top up to plan allotment",
    text: "Each customer is raised to their plan's credit allotment. Nobody loses credits." },
  { id: "add", title: "Add credits",
    text: "Add the same number of credits to every matching customer." },
  { id: "set", title: "Set balance to",
    text: "Set every matching customer's balance to an exact number (can remove credits)." },
];

const num = (v) => Number(v || 0).toLocaleString();
const fmt = (v) => (v ? new Date(v).toLocaleString() : "—");

/** Super admin: allot AI credits in bulk based on subscription plan. */
export default function CreditAllotmentTab() {
  const [plans, setPlans] = useState([]);
  const [form, setForm] = useState({ plan: "professional", mode: "plan_default", amount: 100, only_active: true, reason: "" });
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const [history, setHistory] = useState([]);

  const loadHistory = () => getAdminAllotmentHistory().then((d) => setHistory(d.history || [])).catch(() => {});
  useEffect(() => {
    getSubscriptionPlansForAdmin().then((d) => setPlans(d.plans || [])).catch(() => {});
    loadHistory();
  }, []);

  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setPreview(null); setMsg(null); };
  const payload = (dry) => ({ ...form, amount: Number(form.amount || 0), dry_run: dry });

  const runPreview = async () => {
    setBusy(true); setMsg(null);
    try { setPreview(await adminCreditAllotment(payload(true))); }
    catch (e) { setMsg({ ok: false, text: e.message }); }
    finally { setBusy(false); }
  };

  const apply = async () => {
    const s = preview?.summary;
    if (!s?.customers_changing) return;
    const confirmText = `Apply to ${s.customers_changing} customer(s)? +${s.credits_added} / -${s.credits_removed} credits. This is recorded in the credit ledger.`;
    if (!window.confirm(confirmText)) return;
    setBusy(true);
    try {
      const res = await adminCreditAllotment(payload(false));
      setMsg({ ok: true, text: `Done: ${res.applied} customer(s) updated.` });
      setPreview(null);
      loadHistory();
    } catch (e) { setMsg({ ok: false, text: e.message }); }
    finally { setBusy(false); }
  };

  const planInfo = (id) => plans.find((p) => p.id === id);

  return (
    <div className="row g-3">
      <div className="col-12 col-xl-7">
        <section className="content-panel h-100">
          <div className="panel-heading">
            <div>
              <h5><Coins size={18} className="me-2" />Allot credits by subscription</h5>
              <p>Give AI credits to every customer on a plan at once. Always preview first; each change is written to the credit ledger.</p>
            </div>
          </div>

          <label className="form-label small fw-semibold">1. Which customers?</label>
          <div className="d-flex flex-wrap gap-2 mb-2">
            {["all", ...PLAN_ORDER].map((p) => (
              <button key={p} type="button" onClick={() => set("plan", p)}
                className={`btn btn-sm ${form.plan === p ? "btn-primary" : "btn-outline-secondary"}`}>
                {p !== "all" && <span className="d-inline-block rounded-circle me-1" style={{ width: 8, height: 8, background: PLAN_COLORS[p] }} />}
                {p === "all" ? "All plans" : PLAN_LABELS[p]}
                {p !== "all" && planInfo(p) && <span className="ms-1 opacity-75">({num(planInfo(p).initial_credits)}/cycle)</span>}
              </button>
            ))}
          </div>
          <div className="form-check mb-3">
            <input id="only-active" className="form-check-input" type="checkbox" checked={form.only_active}
              onChange={(e) => set("only_active", e.target.checked)} />
            <label className="form-check-label small" htmlFor="only-active">Skip suspended accounts</label>
          </div>

          <label className="form-label small fw-semibold">2. How?</label>
          <div className="d-grid gap-2 mb-3">
            {MODES.map((m) => (
              <label key={m.id} className={`border rounded-3 p-2 px-3 d-flex gap-2 align-items-start ${form.mode === m.id ? "border-primary bg-light" : ""}`} style={{ cursor: "pointer" }}>
                <input type="radio" name="mode" className="form-check-input mt-1" checked={form.mode === m.id} onChange={() => set("mode", m.id)} />
                <span><span className="fw-semibold small d-block">{m.title}</span><span className="small text-muted">{m.text}</span></span>
              </label>
            ))}
          </div>

          {form.mode !== "plan_default" && (
            <div className="mb-3" style={{ maxWidth: 220 }}>
              <label htmlFor="allot-amount" className="form-label small fw-semibold">Credits</label>
              <input id="allot-amount" type="number" min={form.mode === "add" ? 1 : 0} className="form-control"
                value={form.amount} onChange={(e) => set("amount", e.target.value)} />
            </div>
          )}

          <div className="mb-3">
            <label htmlFor="allot-reason" className="form-label small fw-semibold">Reason (shown in the ledger)</label>
            <input id="allot-reason" className="form-control" maxLength={300} placeholder="e.g. December monthly refill"
              value={form.reason} onChange={(e) => set("reason", e.target.value)} />
          </div>

          <div className="d-flex flex-wrap gap-2">
            <button type="button" className="btn btn-outline-primary" disabled={busy} onClick={runPreview}>
              <Eye size={15} className="me-1" />Preview
            </button>
            <button type="button" className="btn btn-primary" disabled={busy || !preview?.summary?.customers_changing} onClick={apply}>
              <Send size={15} className="me-1" />Apply allotment
            </button>
          </div>

          {msg && <div className={`alert py-2 small mt-3 mb-0 ${msg.ok ? "alert-success" : "alert-danger"}`}>{msg.text}</div>}

          {preview && (
            <div className="mt-3">
              <div className="d-flex flex-wrap gap-3 small mb-2">
                <span>Matched: <strong>{num(preview.summary.matched_customers)}</strong></span>
                <span>Will change: <strong>{num(preview.summary.customers_changing)}</strong></span>
                <span className="text-success">+{num(preview.summary.credits_added)} credits</span>
                {preview.summary.credits_removed > 0 && <span className="text-danger">−{num(preview.summary.credits_removed)} credits</span>}
              </div>
              {preview.preview.length === 0 ? (
                <p className="small text-muted mb-0">No balances would change.</p>
              ) : (
                <div className="table-responsive" style={{ maxHeight: 300 }}>
                  <table className="table table-sm align-middle mb-0">
                    <thead><tr><th>Customer</th><th>Plan</th><th className="text-end">Now</th><th className="text-end">After</th><th className="text-end">Change</th></tr></thead>
                    <tbody>
                      {preview.preview.map((t) => (
                        <tr key={t.id}>
                          <td><div className="small fw-semibold">{t.name}</div><div className="small text-muted">{t.email}</div></td>
                          <td className="small">{PLAN_LABELS[t.plan]}</td>
                          <td className="text-end">{num(t.before)}</td>
                          <td className="text-end fw-semibold">{num(t.after)}</td>
                          <td className={`text-end ${t.change > 0 ? "text-success" : "text-danger"}`}>{t.change > 0 ? "+" : ""}{num(t.change)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </section>
      </div>

      <div className="col-12 col-xl-5">
        <section className="content-panel h-100">
          <div className="panel-heading"><div><h5><History size={18} className="me-2" />Allotment history</h5><p>Every bulk run, newest first.</p></div></div>
          {history.length === 0 ? <p className="text-muted small mb-0">No allotments yet.</p> : (
            <div className="d-grid gap-2">
              {history.map((h) => (
                <div key={h.id} className="border rounded-3 p-2 px-3">
                  <div className="d-flex justify-content-between small">
                    <strong>{h.plan === "all" ? "All plans" : PLAN_LABELS[h.plan]} · {MODES.find((m) => m.id === h.mode)?.title}{h.mode !== "plan_default" ? ` ${num(h.amount)}` : ""}</strong>
                    <span className="text-muted">{fmt(h.created_at)}</span>
                  </div>
                  <div className="small text-muted">
                    {num(h.customers_changed)} customers · <span className="text-success">+{num(h.credits_added)}</span>
                    {h.credits_removed > 0 && <span className="text-danger"> −{num(h.credits_removed)}</span>} · by {h.admin_email}
                  </div>
                  {h.reason && <div className="small">“{h.reason}”</div>}
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
