import { useState } from "react";
import { UserRound } from "lucide-react";

import { useAuth } from "../hooks/useAuth";
import { updateProfileRequest } from "../services/authService";

/** Change own name and company. */
export default function ProfileForm() {
  const { user, refreshUser } = useAuth();
  const [form, setForm] = useState({ name: user?.name || "", company: user?.company || "" });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);

  const unchanged = form.name.trim() === (user?.name || "") && form.company.trim() === (user?.company || "");
  const set = (key) => (e) => {
    setMsg(null);
    setForm((f) => ({ ...f, [key]: e.target.value }));
  };

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      const res = await updateProfileRequest(form);
      setForm({ name: res.user.name, company: res.user.company });
      await refreshUser();
      setMsg({ ok: true, text: res.message });
    } catch (err) {
      setMsg({ ok: false, text: err.message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="content-panel h-100">
      <div className="panel-heading"><div><h5><UserRound size={17} className="me-2" />Your details</h5><p>Your name and company, as shown in your account.</p></div></div>
      <form onSubmit={submit} className="d-grid gap-3">
        <div>
          <label htmlFor="profile-name" className="form-label small fw-semibold">Full name</label>
          <input id="profile-name" className="form-control" autoComplete="name" required minLength={2} maxLength={100}
            value={form.name} onChange={set("name")} />
        </div>
        <div>
          <label htmlFor="profile-company" className="form-label small fw-semibold">Company (optional)</label>
          <input id="profile-company" className="form-control" autoComplete="organization" maxLength={120}
            value={form.company} onChange={set("company")} />
        </div>
        {msg && <div role="status" className={`alert py-2 small mb-0 ${msg.ok ? "alert-success" : "alert-danger"}`}>{msg.text}</div>}
        <div>
          <button type="submit" className="btn btn-primary" disabled={busy || unchanged}>{busy ? "Saving…" : "Save details"}</button>
        </div>
      </form>
    </section>
  );
}