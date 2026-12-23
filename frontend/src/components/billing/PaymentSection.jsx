import { useCallback, useEffect, useState } from "react";
import { FileText, ReceiptText } from "lucide-react";

import InvoiceDialog from "./InvoiceDialog";
import { formatAmount, getBillingDetails, getInvoice, getPayments, PAYMENT_STATUS, saveBillingDetails } from "../../services/billingService";

const day = (v) => new Date(v).toLocaleDateString();

/** Payments, invoices and the customer's details for the invoice. ``refresh`` changes after a payment. */
export default function PaymentSection({ paymentsReady, refresh }) {
  const [payments, setPayments] = useState(null);
  const [details, setDetails] = useState(null);
  const [states, setStates] = useState([]);
  const [open, setOpen] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState(null);

  const load = useCallback(() => getPayments()
    .then((d) => setPayments(d.payments))
    .catch((e) => setMessage({ bad: true, text: e.message })), []);

  useEffect(() => { load(); }, [load, refresh]);
  useEffect(() => {
    getBillingDetails()
      .then((d) => { setDetails(d.details); setStates(d.states); })
      .catch((e) => setMessage({ bad: true, text: e.message }));
  }, []);

  if (!paymentsReady && !payments?.length) return null; // online payment is not in use here

  const india = (details?.country || "").trim().toLowerCase() === "india";
  const set = (key) => (e) => setDetails((d) => ({ ...d, [key]: e.target.value }));
  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    setMessage(null);
    try {
      const saved = await saveBillingDetails(india ? details : { ...details, gstin: "" });
      setDetails(saved.details);
      setMessage({ text: saved.message });
    } catch (err) {
      setMessage({ bad: true, text: err.message });
    } finally {
      setSaving(false);
    }
  };
  const field = (key, label, width, props = {}) => (
    <div className={width}>
      <label className="form-label small" htmlFor={`bill-${key}`}>{label}</label>
      <input id={`bill-${key}`} className="form-control form-control-sm" value={details[key]} onChange={set(key)} {...props} />
    </div>
  );

  return (
    <>
      <section className="content-panel mb-4">
        <div className="panel-heading">
          <div>
            <h5><ReceiptText size={16} className="me-1 text-primary" />Payments &amp; Invoices</h5>
            <p>Every payment for your plan, with its invoice.</p>
          </div>
        </div>
        {payments?.length ? (
          <div className="table-responsive">
            <table className="table align-middle issue-table mb-0">
              <thead><tr><th>Date</th><th>Plan</th><th>Amount</th><th>Status</th><th>Documents</th></tr></thead>
              <tbody>
                {payments.map((p) => (
                  <tr key={p.id}>
                    <td className="text-nowrap">{day(p.date)}</td>
                    <td>
                      <span className="fw-semibold">{p.plan_name}</span>, {p.billing_cycle === "annual" ? "1 year" : "1 month"}
                      {p.period_end && <><br /><small className="text-muted">{day(p.period_start)} to {day(p.period_end)}</small></>}
                    </td>
                    <td className="text-nowrap">
                      {formatAmount(p.amount, p.currency)}
                      {p.refunded_amount > 0 && <><br /><small className="text-muted">{formatAmount(p.refunded_amount, p.currency)} refunded</small></>}
                    </td>
                    <td>
                      <span className={`badge rounded-pill ${PAYMENT_STATUS[p.status].cls}`}>{PAYMENT_STATUS[p.status].text}</span>
                      {p.test && <span className="badge text-bg-light border ms-1">Test</span>}
                      {p.last_error && <><br /><small className="text-muted">{p.last_error}</small></>}
                    </td>
                    <td>
                      {p.documents.map((d) => (
                        <button key={d.id} type="button" className="btn btn-sm btn-outline-secondary text-nowrap me-1 my-1" onClick={() => setOpen(d.id)}>
                          <FileText size={14} /> {d.kind === "credit_note" ? "Credit note" : "Invoice"} {d.number}
                        </button>
                      ))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty-state py-3">{payments ? "No payments yet. Your invoices will appear here." : "Loading payments..."}</div>
        )}
      </section>

      {details && (
        <section className="content-panel mb-4">
          <div className="panel-heading">
            <div>
              <h5>Billing Details</h5>
              <p>Fill these in before you pay. An invoice cannot be changed after it was made.</p>
            </div>
          </div>
          <form onSubmit={save}>
            <div className="row g-3">
              {field("name", "Name or company", "col-md-6", { maxLength: 120, autoComplete: "organization" })}
              {field("country", "Country", "col-md-6", { maxLength: 60, autoComplete: "country-name" })}
              {field("address", "Address", "col-12", { maxLength: 300, autoComplete: "street-address" })}
              {field("city", "City", "col-md-4", { maxLength: 80, autoComplete: "address-level2" })}
              {india ? (
                <div className="col-md-4">
                  <label className="form-label small" htmlFor="bill-state">State</label>
                  <select id="bill-state" className="form-select form-select-sm" value={details.state} onChange={set("state")}>
                    <option value="">Choose a state</option>
                    {details.state && !states.includes(details.state) && <option>{details.state}</option>}
                    {states.map((s) => <option key={s}>{s}</option>)}
                  </select>
                </div>
              ) : field("state", "State or region", "col-md-4", { maxLength: 60 })}
              {field("pincode", india ? "PIN code" : "Postal code", "col-md-4", { maxLength: 12, autoComplete: "postal-code" })}
              {india && field("gstin", "GSTIN (only if you have one)", "col-md-6", { maxLength: 20 })}
            </div>
            <div className="d-flex align-items-center flex-wrap gap-3 mt-3">
              <button type="submit" className="btn btn-sm btn-primary" disabled={saving}>{saving ? "Saving..." : "Save billing details"}</button>
              {message && <span role="status" className={`small ${message.bad ? "text-danger" : "text-success"}`}>{message.text}</span>}
            </div>
          </form>
        </section>
      )}
      {open && <InvoiceDialog id={open} load={getInvoice} onClose={() => setOpen("")} />}
    </>
  );
}
