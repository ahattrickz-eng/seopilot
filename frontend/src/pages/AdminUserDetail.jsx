import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  Ban,
  CheckCircle2,
  Coins,
  FileText,
  Globe,
  KeyRound,
  MailCheck,
  RefreshCw,
  Shield,
  Trash2,
} from "lucide-react";

import Loading from "../components/Loading";
import StatCard from "../components/StatCard";
import { OPTIMIZATION_MODULES, findModule, scoreTone } from "../utils/optimizationModules";
import { useAuth } from "../hooks/useAuth";
import {
  adminAdjustCredits,
  adminDeleteUser,
  adminSetUserEmail,
  adminSetUserPassword,
  adminUpdateUserCompany,
  adminUpdateUserPlan,
  adminUpdateUserRole,
  adminUpdateUserStatus,
  adminVerifyUserEmail,
  getAdminUserDetail,
} from "../services/adminService";

const fmtDate = (v) => (v ? new Date(v).toLocaleString() : "—");

export default function AdminUserDetail() {
  const { userId } = useParams();
  const navigate = useNavigate();
  const { user: me } = useAuth();
  const isSelf = me?.id === userId;

  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [tab, setTab] = useState("websites");

  const [plan, setPlan] = useState("basic");
  const [company, setCompany] = useState("");
  const [creditAmount, setCreditAmount] = useState("");
  const [creditReason, setCreditReason] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [notifyUser, setNotifyUser] = useState(true);

  const generatePassword = () => {
    // Easy to read & type: no 0/O, 1/l/I. Always meets the policy.
    const letters = "abcdefghjkmnpqrstuvwxyz";
    const pick = (s) => s[crypto.getRandomValues(new Uint32Array(1))[0] % s.length];
    const word = Array.from({ length: 4 }, () => pick(letters)).join("");
    const word2 = Array.from({ length: 4 }, () => pick(letters)).join("");
    const digits = Array.from({ length: 4 }, () => pick("23456789")).join("");
    setNewPassword(`${word[0].toUpperCase()}${word.slice(1)}-${word2}-${digits}!`);
    setShowPw(true);
  };
  const pwOk = newPassword.length >= 8 && /[A-Z]/.test(newPassword) && /\d/.test(newPassword) && /[^A-Za-z0-9]/.test(newPassword);

  const load = useCallback(async () => {
    setError("");
    try {
      const res = await getAdminUserDetail(userId);
      setData(res);
      setPlan(res.user.subscription?.plan || "basic");
      setCompany(res.user.company || "");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [userId]);

  useEffect(() => {
    load();
  }, [load]);

  const run = async (action, confirmText) => {
    if (confirmText && !window.confirm(confirmText)) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const res = await action();
      setNotice(res.message || "Done");
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <Loading label="Loading user..." />;
  if (!data) {
    return (
      <div className="fade-in">
        <Link to="/admin/customers"className="btn btn-sm btn-outline-secondary mb-3"><ArrowLeft size={14} /> Back</Link>
        <div className="alert alert-danger">{error || "User not found"}</div>
      </div>
    );
  }

  const u = data.user;
  const suspended = u.account_status === "suspended";

  return (
    <div className="fade-in">
      <div className="page-heading">
        <div>
          <Link to="/admin/customers"className="btn btn-sm btn-outline-secondary mb-2">
            <ArrowLeft size={14} /> All users
          </Link>
          <span className="eyebrow d-block">
            <Shield size={12} className="me-1" />
            USER DETAIL
          </span>
          <h2>
            {u.name}{" "}
            {u.role === "super_admin" && <span className="badge text-bg-dark fs-6 align-middle">ADMIN</span>}
          </h2>
          <p>
            {u.email} ·{" "}
            <span className={`badge rounded-pill ${suspended ? "text-bg-danger" : "text-bg-success"}`}>
              {u.account_status}
            </span>{" "}
            <span className={`badge rounded-pill ${u.email_verified ? "text-bg-success" : "text-bg-warning"}`}>
              {u.email_verified ? "email verified" : "email not verified"}
            </span>
          </p>
          <div className="mb-1"><strong>Company:</strong> {u.company || <span className="muted">No company</span>}</div>
          <small className="muted">
            Registered {fmtDate(u.registration_date)} · Last login {fmtDate(u.last_login)}
          </small>
        </div>
        <button type="button" className="btn btn-sm btn-primary" onClick={load} disabled={busy}>
          <RefreshCw size={14} /> Refresh
        </button>
      </div>

      {error && <div className="alert alert-danger">{error}</div>}
      {notice && <div className="alert alert-success">{notice}</div>}

      <div className="stats-grid mb-4">
        <StatCard label="Websites" value={data.stats.total_websites} icon={Globe} />
        <StatCard label="SEO Reports" value={data.stats.total_reports} icon={FileText} tone="purple" />
        <StatCard
          label="Credits Remaining"
          value={u.credits.remaining}
          note={`Used ${u.credits.used} of ${u.credits.initial}`}
          icon={Coins}
          tone="orange"
        />
        <StatCard
          label="Plan"
          value={<span className="text-capitalize">{u.subscription?.effective_plan || u.subscription?.plan}</span>}
          note={`API keys: ${data.stats.api_keys} · WordPress: ${data.stats.wordpress_sites}`}
          icon={KeyRound}
          tone="green"
        />
      </div>

      {/* Login details: fix a customer's email / password */}
      <section className="content-panel mb-4">
        <div className="panel-heading">
          <div>
            <h5>Login details</h5>
            <p>
              Fix a wrong email or set a new password for a locked-out customer. Customers can also reset their own
              password from “Forgot password?” on the sign-in page.
            </p>
          </div>
        </div>
        {isSelf ? (
          <div className="alert alert-info mb-0 small">
            This is your own account: change your email and password in <Link to="/admin/account">Admin → My Account</Link>.
          </div>
        ) : (
          <div className="row g-3">
            <div className="col-12 col-lg-6">
              <label className="form-label fw-semibold" htmlFor="adm-new-email">Login email</label>
              <div className="d-flex gap-2">
                <input id="adm-new-email" type="email" className="form-control" placeholder={u.email}
                  value={newEmail} onChange={(e) => setNewEmail(e.target.value)} />
                <button type="button" className="btn btn-primary text-nowrap" disabled={busy || !newEmail || newEmail.toLowerCase() === u.email}
                  onClick={() => run(async () => {
                    const res = await adminSetUserEmail(userId, newEmail.trim(), notifyUser);
                    setNewEmail("");
                    return res;
                  }, `Change login email from ${u.email} to ${newEmail.trim()}?`)}>
                  Change email
                </button>
              </div>
            </div>
            <div className="col-12 col-lg-6">
              <label className="form-label fw-semibold" htmlFor="adm-new-pw">New password</label>
              <div className="d-flex gap-2">
                <div className="input-group">
                  <input id="adm-new-pw" type={showPw ? "text" : "password"} className="form-control" autoComplete="new-password"
                    placeholder="8+ chars, capital, number, symbol" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} />
                  <button type="button" className="btn btn-outline-secondary" onClick={() => setShowPw((s) => !s)}>
                    {showPw ? "Hide" : "Show"}
                  </button>
                  <button type="button" className="btn btn-outline-secondary" onClick={generatePassword}>Generate</button>
                </div>
                <button type="button" className="btn btn-primary text-nowrap" disabled={busy || !pwOk}
                  onClick={() => run(async () => {
                    const res = await adminSetUserPassword(userId, newPassword, notifyUser);
                    setNewPassword("");
                    setShowPw(false);
                    return res;
                  }, `Set a new password for ${u.email}? Copy it first; you'll need to tell them securely.`)}>
                  Set password
                </button>
              </div>
              {newPassword && !pwOk && <div className="form-text text-danger">Needs 8+ characters, 1 capital letter, 1 number and 1 symbol.</div>}
            </div>
            <div className="col-12">
              <div className="form-check">
                <input id="adm-notify" className="form-check-input" type="checkbox" checked={notifyUser}
                  onChange={(e) => setNotifyUser(e.target.checked)} />
                <label className="form-check-label small" htmlFor="adm-notify">
                  Email the customer a security notice about the change (the password itself is never emailed)
                </label>
              </div>
            </div>
          </div>
        )}
      </section>

      {/* Actions */}
      <section className="content-panel mb-4">
        <div className="panel-heading">
          <div>
            <h5>Manage user</h5>
            <p>Every action is recorded in System Logs.</p>
          </div>
        </div>

        <div className="row g-3">
          <div className="col-md-12">
            <label className="form-label fw-semibold">Company name</label>
            <div className="d-flex gap-2" style={{ maxWidth: 520 }}>
              <input className="form-control" maxLength={120} placeholder="No company" value={company}
                onChange={(e) => setCompany(e.target.value)} />
              <button type="button" className="btn btn-primary" disabled={busy || company === (u.company || "")}
                onClick={() => run(() => adminUpdateUserCompany(userId, company))}>Save</button>
            </div>
          </div>

          <div className="col-md-4">
            <label className="form-label fw-semibold">Subscription plan</label>
            <div className="d-flex gap-2">
              <select className="form-select" value={plan} onChange={(e) => setPlan(e.target.value)}>
                <option value="basic">Basic (free)</option>
                <option value="professional">Professional</option>
                <option value="business">Business</option>
              </select>
              <button
                type="button"
                className="btn btn-primary"
                disabled={busy || plan === u.subscription?.plan}
                onClick={() => run(() => adminUpdateUserPlan(userId, plan), `Change plan to ${plan}? Plan credits will be granted.`)}
              >
                Save
              </button>
            </div>
          </div>

          <div className="col-md-8">
            <label className="form-label fw-semibold">Adjust credits (use a minus number to remove)</label>
            <div className="d-flex gap-2">
              <input
                type="number"
                className="form-control"
                style={{ maxWidth: 140 }}
                placeholder="e.g. 50 or -20"
                value={creditAmount}
                onChange={(e) => setCreditAmount(e.target.value)}
              />
              <input
                className="form-control"
                placeholder="Reason (optional)"
                value={creditReason}
                onChange={(e) => setCreditReason(e.target.value)}
              />
              <button
                type="button"
                className="btn btn-primary"
                disabled={busy || !Number(creditAmount)}
                onClick={() =>
                  run(async () => {
                    const res = await adminAdjustCredits(userId, Number(creditAmount), creditReason);
                    setCreditAmount("");
                    setCreditReason("");
                    return res;
                  })
                }
              >
                Apply
              </button>
            </div>
          </div>
        </div>

        <div className="d-flex flex-wrap gap-2 mt-4">
          {!u.email_verified && (
            <button type="button" className="btn btn-outline-success" disabled={busy}
              onClick={() => run(() => adminVerifyUserEmail(userId))}>
              <MailCheck size={15} /> Mark email verified
            </button>
          )}
          <button
            type="button"
            className={`btn ${suspended ? "btn-outline-success" : "btn-outline-warning"}`}
            disabled={busy || isSelf}
            title={isSelf ? "You cannot suspend yourself" : ""}
            onClick={() =>
              run(
                () => adminUpdateUserStatus(userId, suspended ? "active" : "suspended"),
                suspended ? null : `Suspend ${u.email}? They will be logged out and blocked.`
              )
            }
          >
            {suspended ? <><CheckCircle2 size={15} /> Activate</> : <><Ban size={15} /> Suspend</>}
          </button>
          <button
            type="button"
            className="btn btn-outline-dark"
            disabled={busy || isSelf}
            onClick={() =>
              run(
                () => adminUpdateUserRole(userId, u.role === "super_admin" ? "user" : "super_admin"),
                u.role === "super_admin"
                  ? `Remove super admin access from ${u.email}?`
                  : `Give ${u.email} FULL super admin access?`
              )
            }
          >
            <Shield size={15} /> {u.role === "super_admin" ? "Remove admin" : "Make super admin"}
          </button>
          <button
            type="button"
            className="btn btn-outline-danger ms-auto"
            disabled={busy || isSelf}
            onClick={async () => {
              if (!window.confirm(`Permanently delete ${u.email} and all their websites and reports? This cannot be undone.`)) return;
              setBusy(true);
              try {
                await adminDeleteUser(userId);
                navigate("/admin/customers", { replace: true });
              } catch (err) {
                setError(err.message);
                setBusy(false);
              }
            }}
          >
            <Trash2 size={15} /> Delete user
          </button>
        </div>
      </section>

      {/* Data tabs */}
      <div className="solver-tabs mb-3" role="tablist">
        {[
          ["websites", `Websites (${data.websites.length})`],
          ["reports", `Reports (${data.reports.length})`],
          ["credits", `Credit history (${data.credit_transactions.length})`],
          ["activity", `Activity (${data.activity.length})`],
        ].map(([id, label]) => (
          <button key={id} type="button" className={`solver-tab ${tab === id ? "active" : ""}`} onClick={() => setTab(id)}>
            {label}
          </button>
        ))}
      </div>

      <section className="content-panel">
        <div className="table-responsive">
          {tab === "websites" && (
            <table className="table align-middle issue-table mb-0">
              <thead>
                <tr><th>Name</th><th>URL</th><th>Added</th><th>Reports</th><th>Latest score</th><th>Modules</th><th>Last audit</th><th /></tr>
              </thead>
              <tbody>
                {data.websites.length === 0 && <tr><td colSpan="8" className="text-center muted py-4">No websites yet</td></tr>}
                {data.websites.map((w) => (
                  <tr key={w.id}>
                    <td className="fw-semibold"><Link to={`/admin/websites/${w.id}`}>{w.name || w.url}</Link></td>
                    <td><a href={w.url} target="_blank" rel="noreferrer">{w.url}</a></td>
                    <td>{fmtDate(w.created_at)}</td>
                    <td>{w.total_reports}</td>
                    <td className="fw-bold">{w.latest_score ?? "—"} {w.latest_grade && <small className="muted">({w.latest_grade})</small>}</td>
                    <td>
                      {w.module_score != null ? (
                        <>
                          <strong style={{ color: scoreTone(w.module_score) }}>{w.module_score}</strong>
                          <div className="d-flex flex-wrap gap-1 mt-1">
                            {OPTIMIZATION_MODULES.filter((m) => w.module_scores?.[m.id] !== undefined).map((m) => (
                              <span key={m.id} className="badge rounded-pill text-bg-light border" title={m.name}>
                                {m.short} <span style={{ color: scoreTone(w.module_scores[m.id]) }}>{w.module_scores[m.id] ?? "N/A"}</span>
                              </span>
                            ))}
                          </div>
                        </>
                      ) : "—"}
                    </td>
                    <td>{fmtDate(w.last_audit_at)}</td>
                    <td>
                      <Link to={`/admin/websites/${w.id}/modules`} className="btn btn-sm btn-outline-primary" style={{ whiteSpace: "nowrap" }}>
                        Audit &amp; fix
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {tab === "reports" && (
            <table className="table align-middle issue-table mb-0">
              <thead>
                <tr><th>Date</th><th>Website</th><th>Score</th><th>Grade</th><th>Pages</th><th>Issues</th><th>Module score</th><th>Modules run</th></tr>
              </thead>
              <tbody>
                {data.reports.length === 0 && <tr><td colSpan="8" className="text-center muted py-4">No reports yet</td></tr>}
                {data.reports.map((r) => (
                  <tr key={r.id}>
                    <td>{fmtDate(r.created_at)}</td>
                    <td>{r.website_name}</td>
                    <td className="fw-bold">{r.score ?? "—"}</td>
                    <td>{r.grade}</td>
                    <td>{r.pages_scanned}</td>
                    <td>{r.total_issues}</td>
                    <td className="fw-bold" style={{ color: scoreTone(r.module_score) }}>{r.module_score ?? "—"}</td>
                    <td><small>{(r.modules || []).map((id) => findModule(id)?.short || id).join(", ") || "—"}</small></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {tab === "credits" && (
            <table className="table align-middle issue-table mb-0">
              <thead>
                <tr><th>Date</th><th>Operation</th><th>Type</th><th>Change</th><th>Balance after</th><th>Status</th></tr>
              </thead>
              <tbody>
                {data.credit_transactions.length === 0 && <tr><td colSpan="6" className="text-center muted py-4">No credit activity</td></tr>}
                {data.credit_transactions.map((t, i) => {
                  const added = Number(t.credits_added || 0);
                  const deducted = Number(t.credits_deducted || 0);
                  const change = added > 0 ? `+${added}` : deducted > 0 ? `-${deducted}` : "0";
                  return (
                    <tr key={t.id || i}>
                      <td>{fmtDate(t.created_at)}</td>
                      <td>{t.operation_name}</td>
                      <td>{t.transaction_type}</td>
                      <td className={`fw-bold ${added > 0 ? "text-success" : "text-danger"}`}>{change}</td>
                      <td>{t.credits_after}</td>
                      <td>{t.status}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}

          {tab === "activity" && (
            <table className="table align-middle issue-table mb-0">
              <thead>
                <tr><th>Date</th><th>Event</th><th>Message</th><th>Severity</th></tr>
              </thead>
              <tbody>
                {data.activity.length === 0 && <tr><td colSpan="4" className="text-center muted py-4">No activity</td></tr>}
                {data.activity.map((l, i) => (
                  <tr key={l.id || i}>
                    <td style={{ whiteSpace: "nowrap" }}>{fmtDate(l.created_at)}</td>
                    <td>{l.event_type}</td>
                    <td>{l.message}</td>
                    <td>{l.severity}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </section>
    </div>
  );
}
