import { useEffect, useMemo, useState } from "react";
import { CheckCircle2, KeyRound, PlugZap, RotateCcw, Save, XCircle } from "lucide-react";
import Loading from "../Loading";
import {
  getAdminSettings,
  saveAdminSettings,
  testAdminSetting,
} from "../../services/adminService";

// Which "Test connection" buttons each group shows
const GROUP_TESTS = {
  ai: [
    { target: "anthropic", label: "Test Claude" },
    { target: "openai", label: "Test OpenAI" },
  ],
  payments: [{ target: "razorpay", label: "Test Razorpay" }],
  email: [{ target: "smtp", label: "Test SMTP sign-in" }],
};

const SOURCE_BADGE = {
  admin: { cls: "text-bg-primary", text: "Saved here" },
  env: { cls: "text-bg-light border", text: "From .env" },
  unset: { cls: "text-bg-warning", text: "Not set" },
};

const fmtDate = (v) => (v ? new Date(v).toLocaleString() : "");

/** Super admin: every key, price and business detail, editable without touching .env. */
export default function SettingsTab() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [active, setActive] = useState("ai");
  const [draft, setDraft] = useState({}); // key -> edited value (secrets: new value only)
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState(null); // {ok, text}
  const [tests, setTests] = useState({}); // target -> {ok, message, busy}

  const load = () =>
    getAdminSettings()
      .then((d) => { setData(d); setError(""); })
      .catch((e) => setError(e.message));

  useEffect(() => { load(); }, []);

  const group = useMemo(() => data?.groups.find((g) => g.id === active), [data, active]);
  const dirtyKeys = group ? group.fields.filter((f) => f.key in draft).map((f) => f.key) : [];

  const setField = (key, value) => setDraft((d) => ({ ...d, [key]: value }));
  const resetDraft = () => {
    if (!group) return;
    setDraft((d) => {
      const next = { ...d };
      group.fields.forEach((f) => delete next[f.key]);
      return next;
    });
  };

  const save = async () => {
    if (!dirtyKeys.length) return;
    setSaving(true);
    setNotice(null);
    try {
      const values = Object.fromEntries(dirtyKeys.map((k) => [k, draft[k]]));
      const res = await saveAdminSettings({ values });
      setData(res);
      resetDraft();
      setNotice({ ok: true, text: `Saved: ${res.changed.length} setting(s). Live now, no restart needed.` });
    } catch (e) {
      setNotice({ ok: false, text: e.message });
    } finally {
      setSaving(false);
    }
  };

  const revert = async (key) => {
    setNotice(null);
    try {
      const res = await saveAdminSettings({ clear: [key] });
      setData(res);
      setDraft((d) => { const n = { ...d }; delete n[key]; return n; });
      setNotice({ ok: true, text: "Reverted to the .env value." });
    } catch (e) {
      setNotice({ ok: false, text: e.message });
    }
  };

  const runTest = async (target) => {
    setTests((t) => ({ ...t, [target]: { busy: true } }));
    try {
      const values = group ? Object.fromEntries(dirtyKeys.map((k) => [k, draft[k]])) : {};
      const res = await testAdminSetting(target, values);
      setTests((t) => ({ ...t, [target]: res }));
    } catch (e) {
      setTests((t) => ({ ...t, [target]: { ok: false, message: e.message } }));
    }
  };

  const renderInput = (f) => {
    const edited = f.key in draft;
    const value = edited ? draft[f.key] : f.value;
    const id = `set-${f.key}`;

    if (f.secret) {
      return (
        <input id={id} type="password" autoComplete="new-password" className="form-control"
          placeholder={f.is_set ? `${f.hint}  (leave blank to keep)` : "Paste key…"}
          value={edited ? draft[f.key] : ""}
          onChange={(e) => setField(f.key, e.target.value)} />
      );
    }
    if (f.type === "bool") {
      return (
        <div className="form-check form-switch mt-1">
          <input id={id} className="form-check-input" type="checkbox" role="switch"
            checked={!!value} onChange={(e) => setField(f.key, e.target.checked)} />
          <label className="form-check-label small text-muted" htmlFor={id}>{value ? "On" : "Off"}</label>
        </div>
      );
    }
    if (f.type === "choice") {
      return (
        <select id={id} className="form-select" value={value ?? ""} onChange={(e) => setField(f.key, e.target.value)}>
          {f.choices.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
      );
    }
    if (f.type === "text") {
      return (
        <textarea id={id} rows={3} className="form-control" value={value ?? ""}
          onChange={(e) => setField(f.key, e.target.value)} />
      );
    }
    const numeric = f.type === "int" || f.type === "float";
    return (
      <input id={id} className="form-control" type={numeric ? "number" : "text"} min={numeric ? 0 : undefined}
        step={f.type === "float" ? "0.01" : undefined} value={value ?? ""}
        onChange={(e) => setField(f.key, e.target.value)} />
    );
  };

  if (error) return <div className="alert alert-danger">{error}</div>;
  if (!data) return <Loading label="Loading settings..." />;

  return (
    <section className="content-panel">
      <div className="panel-heading flex-wrap gap-2">
        <div>
          <h5><KeyRound size={18} className="me-2" />Platform settings</h5>
          <p>
            API keys, payments, invoice details, email and pricing. Saved values override <code>.env</code> instantly.
            Secrets are encrypted and never shown again.
            {data.updated_at && <> Last change {fmtDate(data.updated_at)}{data.updated_by ? ` by ${data.updated_by}` : ""}.</>}
          </p>
        </div>
      </div>

      <div className="row g-3">
        <div className="col-12 col-lg-3">
          <div className="list-group">
            {data.groups.map((g) => {
              const missing = g.fields.filter((f) => f.source === "unset").length;
              return (
                <button key={g.id} type="button" onClick={() => { setActive(g.id); setNotice(null); }}
                  className={`list-group-item list-group-item-action d-flex justify-content-between align-items-center ${active === g.id ? "active" : ""}`}>
                  <span>{g.title}</span>
                  {missing > 0 && <span className={`badge rounded-pill ${active === g.id ? "text-bg-light" : "text-bg-warning"}`}>{missing}</span>}
                </button>
              );
            })}
          </div>
        </div>

        <div className="col-12 col-lg-9">
          {group && (
            <div className="border rounded-3 p-3 p-md-4" style={{ borderColor: "#edf0f5" }}>
              <div className="d-flex flex-wrap justify-content-between align-items-start gap-2 mb-3">
                <div>
                  <h6 className="mb-1">{group.title}</h6>
                  <p className="text-muted small mb-0">{group.description}</p>
                </div>
                <div className="d-flex flex-wrap gap-2">
                  {(GROUP_TESTS[group.id] || []).map((t) => (
                    <button key={t.target} type="button" className="btn btn-sm btn-outline-primary"
                      disabled={tests[t.target]?.busy} onClick={() => runTest(t.target)}>
                      <PlugZap size={14} className="me-1" />{tests[t.target]?.busy ? "Testing…" : t.label}
                    </button>
                  ))}
                </div>
              </div>

              {(GROUP_TESTS[group.id] || []).map((t) => {
                const r = tests[t.target];
                if (!r || r.busy) return null;
                return (
                  <div key={t.target} className={`alert py-2 small d-flex align-items-center gap-2 ${r.ok ? "alert-success" : "alert-danger"}`}>
                    {r.ok ? <CheckCircle2 size={16} /> : <XCircle size={16} />}<span><strong>{t.label.replace("Test ", "")}:</strong> {r.message}</span>
                  </div>
                );
              })}

              <div className="row g-3">
                {group.fields.map((f) => {
                  const badge = SOURCE_BADGE[f.source] || SOURCE_BADGE.unset;
                  const wide = f.type === "text" || f.secret;
                  return (
                    <div key={f.key} className={wide ? "col-12" : "col-12 col-md-6"}>
                      <div className="d-flex justify-content-between align-items-center mb-1 gap-2">
                        <label htmlFor={`set-${f.key}`} className="form-label small fw-semibold mb-0">{f.label}</label>
                        <span className="d-flex align-items-center gap-1">
                          <span className={`badge ${badge.cls}`} style={{ fontWeight: 500 }}>{badge.text}</span>
                          {f.source === "admin" && (
                            <button type="button" className="btn btn-link btn-sm p-0 text-muted" title="Revert to .env value"
                              onClick={() => revert(f.key)}><RotateCcw size={13} /></button>
                          )}
                        </span>
                      </div>
                      {renderInput(f)}
                      {f.help && <div className="form-text">{f.help}</div>}
                    </div>
                  );
                })}
              </div>

              {notice && (
                <div className={`alert py-2 small mt-3 mb-0 ${notice.ok ? "alert-success" : "alert-danger"}`}>{notice.text}</div>
              )}

              <div className="d-flex flex-wrap gap-2 justify-content-end mt-3">
                <button type="button" className="btn btn-outline-secondary" disabled={!dirtyKeys.length || saving} onClick={resetDraft}>
                  Discard changes
                </button>
                <button type="button" className="btn btn-primary" disabled={!dirtyKeys.length || saving} onClick={save}>
                  <Save size={15} className="me-1" />{saving ? "Saving…" : `Save ${group.title}`}
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
