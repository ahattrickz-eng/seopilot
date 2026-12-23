import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, CheckCircle2, Circle, Download, FileText, Banknote, Mail, RefreshCw, Undo2, Wallet } from "lucide-react";

import StatCard from "../StatCard";
import Dialog from "../insights/Dialog";
import InvoiceDialog from "../billing/InvoiceDialog";
import api from "../../services/api";
import {
  checkPayment, downloadInvoices, emailInvoice, formatAmount, getAdminInvoice, getAdminPayments, getPaymentSetup,
  PAYMENT_STATUS, refundPayment,
} from "../../services/billingService";

const PAGE = 25;
const when = (v) => new Date(v).toLocaleString();
const isoDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const REFUND_TEXT = { requested: "no answer yet", pending: "on its way", processed: "done", failed: "failed" };

/** The same request id is used until the dialog closes, so pressing twice never pays back twice. */
function RefundDialog({ payment, onClose, onDone }) {
  const left = payment.amount - payment.refunded_amount;
  const [requestId] = useState(() => Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("-"));
  const [amount, setAmount] = useState((left / 100).toFixed(2));
  const [reason, setReason] = useState("");
  const [endPlan, setEndPlan] = useState(true);
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const cents = Math.round(Number(amount) * 100);
  const full = cents === left;

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setSent(true);
    setError("");
    try {
      onDone((await refundPayment(payment.id, { amount: cents, reason, end_plan: full && endPlan, request_id: requestId })).message);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <Dialog title="Refund a payment" onClose={onClose}
      footer={<>
        <button type="button" className="btn btn-outline-secondary" onClick={onClose}>Cancel</button>
        <button type="submit" form="refund-form" className="btn btn-danger" disabled={busy || !(cents >= 100 && cents <= left)}>
          {busy ? "Refunding..." : `Refund ${cents > 0 ? formatAmount(cents, payment.currency) : ""}`}
        </button>
      </>}>
      <form id="refund-form" onSubmit={submit}>
        <p>{payment.user_email} paid {formatAmount(payment.amount, payment.currency)} for the {payment.plan_name} plan. You can refund up to {formatAmount(left, payment.currency)}.</p>
        <label className="form-label" htmlFor="refund-amount">Amount ({payment.currency})</label>
        <input id="refund-amount" type="number" step="0.01" min="1" max={left / 100} className="form-control mb-3" required
          value={amount} disabled={sent} onChange={(e) => setAmount(e.target.value)} />
        <label className="form-label" htmlFor="refund-reason">Reason (only admins see this)</label>
        <input id="refund-reason" className="form-control mb-3" maxLength={300} value={reason} disabled={sent} onChange={(e) => setReason(e.target.value)} />
        {full && (
          <label className="d-flex gap-2 align-items-start mb-0">
            <input type="checkbox" className="form-check-input flex-shrink-0" checked={endPlan} disabled={sent} onChange={(e) => setEndPlan(e.target.checked)} />
            <span>Move the customer to the Basic plan now. Their remaining AI credits are removed.</span>
          </label>
        )}
        {error && <div className="alert alert-danger mt-3 mb-0">{error}</div>}
      </form>
    </Dialog>
  );
}

/** Super admin: is online payment ready, what came in, invoices and refunds. */
export default function PaymentsTab() {
  const [setup, setSetup] = useState(null);
  const [data, setData] = useState(null);
  const [status, setStatus] = useState("all");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [busy, setBusy] = useState("");
  const [refund, setRefund] = useState(null);
  const [invoice, setInvoice] = useState("");
  const [message, setMessage] = useState(null);
  const [from, setFrom] = useState(() => isoDay(new Date(new Date().getFullYear(), new Date().getMonth(), 1)));
  const [to, setTo] = useState(() => isoDay(new Date()));

  const load = useCallback(() => getAdminPayments({ status, search: search.trim(), page, page_size: PAGE }), [status, search, page]);

  useEffect(() => { getPaymentSetup().then(setSetup).catch((e) => setMessage({ bad: true, text: e.message })); }, []);
  useEffect(() => {
    let active = true;
    const t = setTimeout(() => {
      load().then((d) => active && setData(d)).catch((e) => active && setMessage({ bad: true, text: e.message }));
    }, 250);
    return () => { active = false; clearTimeout(t); };
  }, [load]);

  const run = async (id, work) => {
    setBusy(id);
    setMessage(null);
    try {
      const result = await work();
      if (result?.message) setMessage({ text: result.message });
      setData(await load());
    } catch (e) {
      setMessage({ bad: true, text: e.message });
    } finally {
      setBusy("");
    }
  };

  const totals = data?.totals || [];
  const real = totals.filter((t) => !t.test);
  const sum = (key) => (real.length ? real.map((t) => formatAmount(t[key], t.currency)).join(" + ") : data ? "0" : "—");
  const tests = totals.filter((t) => t.test).reduce((n, t) => n + t.count, 0);
  const webhook = setup && `${new URL(api.defaults.baseURL, window.location.origin).origin}${setup.webhook_path}`;
  const local = webhook && /\/\/(localhost|127\.)/.test(webhook);
  const pages = Math.max(1, Math.ceil((data?.total || 0) / PAGE));
  const filtered = status !== "all" || Boolean(search.trim());

  return (
    <div>
      <div className="stats-grid mb-3">
        <StatCard label="Received this month" value={sum("this_month")} icon={Banknote} tone="green" />
        <StatCard label="Received in total" value={sum("received")} icon={Wallet}
          note={`${real.reduce((n, t) => n + t.count, 0)} payments${tests ? `, and ${tests} test payments not counted` : ""}`} />
        <StatCard label="Refunded" value={sum("refunded")} icon={Undo2} tone="purple" />
        <StatCard label="Needs a look" value={data?.attention ?? "—"} icon={AlertTriangle} tone="orange" />
      </div>

      {setup && (
        <details className="content-panel mb-3" open={!setup.ready}>
          <summary className="fw-bold">{setup.ready ? "Online payment is ready" : "Online payment is not ready yet"}</summary>
          <ul className="list-unstyled mt-3 mb-3">
            {setup.steps.map((s) => (
              <li key={s.name} className="d-flex gap-2 mb-2">
                {s.ok ? <CheckCircle2 size={18} className="text-success flex-shrink-0 mt-1" aria-label="Done" />
                  : s.needed ? <AlertTriangle size={18} className="text-warning flex-shrink-0 mt-1" aria-label="To do" />
                  : <Circle size={18} className="text-muted flex-shrink-0 mt-1" aria-label="Optional" />}
                <span><strong>{s.name}.</strong> {s.text}</span>
              </li>
            ))}
          </ul>
          <p className="mb-1">Webhook address for Razorpay: <code style={{ overflowWrap: "anywhere" }}>{webhook}</code></p>
          {local && <p className="small text-muted mb-1">This address only works on your own computer. Razorpay needs the public address of your server.</p>}
          <p className="small text-muted">Events to choose there: {setup.webhook_events.join(", ")}</p>
          <Link className="btn btn-sm btn-primary" to="/admin/settings">Open Settings</Link>
        </details>
      )}

      <section className="content-panel">
        <div className="panel-heading flex-wrap gap-2">
          <div>
            <h5>Payments</h5>
            <p>Every order customers made, newest first.</p>
          </div>
          <div className="d-flex flex-wrap gap-2">
            <input className="form-control form-control-sm" style={{ width: 220 }} placeholder="Email, order or payment ID"
              aria-label="Search payments" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
            <select className="form-select form-select-sm" style={{ width: "auto" }} aria-label="Filter by status"
              value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
              <option value="all">All payments</option>
              <option value="paid">Paid</option>
              <option value="refunded">Refunded</option>
              <option value="failed">Failed</option>
              <option value="open">Not finished</option>
              <option value="attention">Needs a look</option>
            </select>
          </div>
        </div>

        {message && <div role="status" className={`alert py-2 ${message.bad ? "alert-danger" : "alert-success"}`}>{message.text}</div>}

        <div className="table-responsive">
          <table className="table align-middle issue-table mb-0">
            <thead><tr><th>Date</th><th>Customer</th><th>Plan</th><th>Amount</th><th>Status</th><th>Documents</th><th>Action</th></tr></thead>
            <tbody>
              {!data && <tr><td colSpan="7" className="text-center text-muted py-4">Loading payments...</td></tr>}
              {data?.payments.length === 0 && (
                <tr><td colSpan="7" className="text-center text-muted py-4">{filtered ? "No payment matches this search." : "No customer has paid yet."}</td></tr>
              )}
              {data?.payments.map((p) => (
                <tr key={p.id}>
                  <td>{when(p.date)}</td>
                  <td style={{ maxWidth: 210, overflowWrap: "anywhere" }}>
                    <Link to={`/admin/users/${p.user_id}`}>{p.user_email || "Customer"}</Link>
                    <br /><small className="text-muted">{p.payment_id || p.order_id}</small>
                  </td>
                  <td>{p.plan_name}, {p.billing_cycle === "annual" ? "1 year" : "1 month"}</td>
                  <td className="text-nowrap">
                    {formatAmount(p.amount, p.currency)}
                    {p.refunds.map((r) => (
                      <div key={r.id} className="small text-muted" title={[r.reason, r.by, r.error].filter(Boolean).join(" · ")}>
                        −{formatAmount(r.amount, p.currency)} {REFUND_TEXT[r.status]}
                      </div>
                    ))}
                  </td>
                  <td>
                    <span className={`badge rounded-pill ${PAYMENT_STATUS[p.status].cls}`}>{PAYMENT_STATUS[p.status].text}</span>
                    {p.test && <span className="badge text-bg-light border ms-1">Test</span>}
                    {(p.attention || p.last_error) && <div className={`small ${p.attention ? "text-danger" : "text-muted"}`}>{p.attention || p.last_error}</div>}
                  </td>
                  <td>
                    {p.documents.map((d) => (
                      <div key={d.id} className="d-flex gap-1 my-1">
                        <button type="button" className="btn btn-sm btn-outline-secondary text-nowrap" onClick={() => setInvoice(d.id)}>
                          <FileText size={14} /> {d.number}
                        </button>
                        <button type="button" className="btn btn-sm btn-outline-secondary" disabled={Boolean(busy)} aria-label={`Email ${d.number} to the customer`}
                          title={d.email_status === "sent" ? "Emailed. Send it again" : d.email_status === "failed" ? "The email failed. Send it again" : "Email it to the customer"}
                          onClick={() => run(d.id, () => emailInvoice(d.id))}><Mail size={14} /></button>
                      </div>
                    ))}
                  </td>
                  <td>
                    <div className="d-inline-flex flex-column gap-1">
                      <button type="button" className="btn btn-sm btn-outline-secondary text-nowrap" disabled={Boolean(busy)}
                        title="Ask Razorpay for the newest status" onClick={() => run(p.id, () => checkPayment(p.id))}>
                        <RefreshCw size={14} /> {busy === p.id ? "Checking..." : "Check"}
                      </button>
                      {p.payment_id && p.refunded_amount < p.amount && (
                        <button type="button" className="btn btn-sm btn-outline-danger text-nowrap" disabled={Boolean(busy)} onClick={() => setRefund(p)}>
                          <Undo2 size={14} /> Refund
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {pages > 1 && (
          <div className="d-flex align-items-center gap-2 mt-3">
            <button type="button" className="btn btn-sm btn-outline-secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
            <small>Page {page} of {pages}</small>
            <button type="button" className="btn btn-sm btn-outline-secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button>
          </div>
        )}
      </section>

      <section className="content-panel mt-3">
        <div className="panel-heading"><div><h5>Invoices for your accountant</h5><p>One file with every invoice and credit note, with the GST amounts. Test payments are left out.</p></div></div>
        <div className="d-flex flex-wrap align-items-end gap-2">
          <label className="small">From<input type="date" className="form-control form-control-sm" value={from} max={to} onChange={(e) => setFrom(e.target.value)} /></label>
          <label className="small">To<input type="date" className="form-control form-control-sm" value={to} min={from} onChange={(e) => setTo(e.target.value)} /></label>
          <button type="button" className="btn btn-sm btn-primary" disabled={!from || !to || Boolean(busy)} onClick={() => run("export", () => downloadInvoices(from, to))}>
            <Download size={14} /> Download CSV
          </button>
        </div>
      </section>

      {refund && <RefundDialog payment={refund} onClose={() => { setRefund(null); run("reload", async () => null); }}
        onDone={(text) => { setRefund(null); run("reload", async () => ({ message: text })); }} />}
      {invoice && <InvoiceDialog id={invoice} load={getAdminInvoice} onClose={() => setInvoice("")} />}
    </div>
  );
}
