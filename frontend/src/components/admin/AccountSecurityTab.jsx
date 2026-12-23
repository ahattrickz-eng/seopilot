import { useState } from "react";
import { Eye, EyeOff, Lock, Mail, ShieldCheck } from "lucide-react";
import ProfileForm from "../ProfileForm";
import { useAuth } from "../../hooks/useAuth";
import { changeEmailRequest, changePasswordRequest } from "../../services/authService";

const RULES = [
  { test: (p) => p.length >= 8, text: "8+ characters" },
  { test: (p) => /[A-Z]/.test(p), text: "1 capital letter" },
  { test: (p) => /\d/.test(p), text: "1 number" },
  { test: (p) => /[^A-Za-z0-9]/.test(p), text: "1 symbol" },
];

function PasswordInput({ id, value, onChange, autoComplete, placeholder }) {
  const [show, setShow] = useState(false);
  return (
    <div className="input-group">
      <input id={id} type={show ? "text" : "password"} className="form-control" value={value}
        autoComplete={autoComplete} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} required />
      <button type="button" className="btn btn-outline-secondary" onClick={() => setShow((s) => !s)}
        aria-label={show ? "Hide password" : "Show password"}>
        {show ? <EyeOff size={15} /> : <Eye size={15} />}
      </button>
    </div>
  );
}

/**
 * Change own login email and password (current password required).
 * Used by the super admin, and inside the customer's Settings page (embedded).
 */
export default function AccountSecurityTab({ embedded = false }) {
  const { user, refreshUser } = useAuth();

  const [emailForm, setEmailForm] = useState({ new_email: "", current_password: "" });
  const [emailMsg, setEmailMsg] = useState(null);
  const [emailBusy, setEmailBusy] = useState(false);
  const [code, setCode] = useState(null); // null = not asked yet; a string once a code was emailed

  const [pwForm, setPwForm] = useState({ current_password: "", new_password: "", confirm: "" });
  const [pwMsg, setPwMsg] = useState(null);
  const [pwBusy, setPwBusy] = useState(false);

  const rulesOk = RULES.every((r) => r.test(pwForm.new_password));
  const matches = pwForm.new_password && pwForm.new_password === pwForm.confirm;

  const submitEmail = async (e) => {
    e.preventDefault();
    setEmailBusy(true); setEmailMsg(null);
    try {
      const res = await changeEmailRequest(code === null ? emailForm : { ...emailForm, otp: code.trim() });
      setEmailMsg({ ok: true, text: res.message });
      if (res.code_sent) {
        setCode("");
        return;
      }
      setCode(null);
      setEmailForm({ new_email: "", current_password: "" });
      if (refreshUser) await refreshUser();
    } catch (err) {
      setEmailMsg({ ok: false, text: err.message });
    } finally {
      setEmailBusy(false);
    }
  };

  const submitPassword = async (e) => {
    e.preventDefault();
    if (!rulesOk || !matches) return;
    setPwBusy(true); setPwMsg(null);
    try {
      const res = await changePasswordRequest({ current_password: pwForm.current_password, new_password: pwForm.new_password });
      setPwMsg({ ok: true, text: `${res.message}. Use the new password next time you log in.` });
      setPwForm({ current_password: "", new_password: "", confirm: "" });
    } catch (err) {
      setPwMsg({ ok: false, text: err.message });
    } finally {
      setPwBusy(false);
    }
  };

  return (
    <div className="row g-3">
      {!embedded && <div className="col-12">
        <section className="content-panel">
          <div className="d-flex flex-wrap align-items-center gap-3">
            <span className="d-grid rounded-3" style={{ width: 44, height: 44, placeItems: "center", background: "#eeeeff", color: "#5856e8" }}>
              <ShieldCheck size={22} />
            </span>
            <div>
              <h5 className="mb-0">Account security</h5>
              <div className="text-muted small">
                Signed in as <strong>{user?.email}</strong> · {user?.role === "super_admin" ? "Super admin" : user?.role}
              </div>
            </div>
          </div>
        </section>
      </div>}
      {!embedded && <div className="col-12"><ProfileForm /></div>}

      <div className="col-12 col-lg-6">
        <section className="content-panel h-100">
          <div className="panel-heading"><div><h5><Mail size={17} className="me-2" />Change login email</h5><p>You'll sign in with the new email from now on.</p></div></div>
          <form onSubmit={submitEmail} className="d-grid gap-3">
            <div>
              <label htmlFor="cur-email" className="form-label small fw-semibold">Current email</label>
              <input id="cur-email" className="form-control" value={user?.email || ""} disabled />
            </div>
            <div>
              <label htmlFor="new-email" className="form-label small fw-semibold">New email</label>
              <input id="new-email" type="email" className="form-control" autoComplete="email" required disabled={code !== null}
                value={emailForm.new_email} onChange={(e) => setEmailForm((f) => ({ ...f, new_email: e.target.value }))} />
            </div>
            <div>
              <label htmlFor="email-pw" className="form-label small fw-semibold">Current password (to confirm it's you)</label>
              <PasswordInput id="email-pw" autoComplete="current-password" value={emailForm.current_password}
                onChange={(v) => setEmailForm((f) => ({ ...f, current_password: v }))} />
            </div>
            {code !== null && (
              <div>
                <label htmlFor="email-code" className="form-label small fw-semibold">Code from your new email</label>
                <input id="email-code" className="form-control" inputMode="numeric" autoComplete="one-time-code" maxLength={10} required
                  value={code} onChange={(e) => setCode(e.target.value)} />
              </div>
            )}
            {emailMsg && <div role="status" className={`alert py-2 small mb-0 ${emailMsg.ok ? "alert-success" : "alert-danger"}`}>{emailMsg.text}</div>}
            <div className="d-flex flex-wrap gap-2">
              <button type="submit" className="btn btn-primary"
                disabled={emailBusy || !emailForm.new_email || !emailForm.current_password || (code !== null && code.trim().length < 4)}>
                {emailBusy ? "Please wait…" : code === null ? "Update email" : "Confirm code"}
              </button>
              {code !== null && (
                <button type="button" className="btn btn-outline-secondary" disabled={emailBusy}
                  onClick={() => { setCode(null); setEmailMsg(null); }}>
                  Cancel
                </button>
              )}
            </div>
          </form>
        </section>
      </div>

      <div className="col-12 col-lg-6">
        <section className="content-panel h-100">
          <div className="panel-heading"><div><h5><Lock size={17} className="me-2" />Change password</h5><p>Choose a strong password you don't use anywhere else.</p></div></div>
          <form onSubmit={submitPassword} className="d-grid gap-3">
            <div>
              <label htmlFor="pw-cur" className="form-label small fw-semibold">Current password</label>
              <PasswordInput id="pw-cur" autoComplete="current-password" value={pwForm.current_password}
                onChange={(v) => setPwForm((f) => ({ ...f, current_password: v }))} />
            </div>
            <div>
              <label htmlFor="pw-new" className="form-label small fw-semibold">New password</label>
              <PasswordInput id="pw-new" autoComplete="new-password" value={pwForm.new_password}
                onChange={(v) => setPwForm((f) => ({ ...f, new_password: v }))} />
              <div className="d-flex flex-wrap gap-2 mt-2">
                {RULES.map((r) => {
                  const ok = r.test(pwForm.new_password);
                  return (
                    <span key={r.text} className={`badge fw-normal ${ok ? "text-bg-success" : "text-bg-light border"}`}>
                      {ok ? "✓ " : ""}{r.text}
                    </span>
                  );
                })}
              </div>
            </div>
            <div>
              <label htmlFor="pw-confirm" className="form-label small fw-semibold">Confirm new password</label>
              <PasswordInput id="pw-confirm" autoComplete="new-password" value={pwForm.confirm}
                onChange={(v) => setPwForm((f) => ({ ...f, confirm: v }))} />
              {pwForm.confirm && !matches && <div className="form-text text-danger">Passwords don't match.</div>}
            </div>
            {pwMsg && <div role="status" className={`alert py-2 small mb-0 ${pwMsg.ok ? "alert-success" : "alert-danger"}`}>{pwMsg.text}</div>}
            <div>
              <button type="submit" className="btn btn-primary" disabled={pwBusy || !pwForm.current_password || !rulesOk || !matches}>
                {pwBusy ? "Saving…" : "Update password"}
              </button>
            </div>
          </form>
        </section>
      </div>
    </div>
  );
}
