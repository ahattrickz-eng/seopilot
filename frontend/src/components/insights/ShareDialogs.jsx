import { Check, Copy } from "lucide-react";
import { useEffect, useState } from "react";

import { useAuth } from "../../hooks/useAuth";
import { deleteSchedule, getSchedule, saveSchedule, sendReportNow, shareDashboard, stopSharing } from "../../services/insightsService";
import Dialog from "./Dialog";

const when = (value) => new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

export function ShareDialog({ dashboard, onClose, onChange }) {
  const [days, setDays] = useState(30);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const { share } = dashboard;
  const link = share?.open ? `${window.location.origin}/insights/shared/${share.token}` : "";
  const run = async (work) => {
    setBusy(true);
    setError("");
    try { onChange(await work()); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const copy = async () => {
    try { await navigator.clipboard.writeText(link); setCopied(true); setTimeout(() => setCopied(false), 2000); } catch { setError("Copy the link by hand"); }
  };
  return (
    <Dialog title="Share this dashboard" onClose={onClose}>
      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      <p>Anyone with the link can see this dashboard, use its filters and download the data of its charts, without signing in. They cannot change it.</p>
      {link && (
        <>
          <div className="input-group mb-2"><input className="form-control" readOnly aria-label="Link" value={link} onFocus={(e) => e.target.select()} /><button type="button" className="btn btn-outline-primary" onClick={copy}>{copied ? <Check size={15} /> : <Copy size={15} />} {copied ? "Copied" : "Copy"}</button></div>
          <p className="text-muted small">{share.expires_at ? `Works until ${when(share.expires_at)}` : "Works until you turn it off"}. Opened {share.views || 0} {share.views === 1 ? "time" : "times"}.</p>
        </>
      )}
      <div className="d-flex gap-2 align-items-end flex-wrap">
        <label className="ins-row flex-grow-1 mb-0"><span>The link works for</span><select className="form-select" value={days ?? ""} onChange={(e) => setDays(e.target.value ? Number(e.target.value) : null)}><option value={7}>7 days</option><option value={30}>30 days</option><option value={90}>90 days</option><option value="">No end date</option></select></label>
        <button type="button" className="btn btn-primary" disabled={busy} onClick={() => run(() => shareDashboard(dashboard.id, days))}>{link ? "Change end date" : "Create link"}</button>
        {link && <button type="button" className="btn btn-outline-danger" disabled={busy} onClick={() => run(() => stopSharing(dashboard.id))}>Turn off</button>}
      </div>
    </Dialog>
  );
}

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export function ScheduleDialog({ dashboard, onClose }) {
  const { user } = useAuth();
  const [plan, setPlan] = useState(null);
  const [saved, setSaved] = useState(null);
  const [ready, setReady] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const take = (answer) => {
    setReady(answer.email_ready);
    setSaved(answer.schedule);
    const s = answer.schedule || { frequency: "weekly", weekday: 0, day: 1, hour: 8, recipients: [user?.email || ""], enabled: true };
    setPlan({ ...s, recipients: s.recipients.join(", ") });
  };
  useEffect(() => { getSchedule(dashboard.id).then(take).catch((e) => setError(e.message)); }, [dashboard.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const run = async (work) => {
    setBusy(true);
    setError("");
    setNote("");
    try { await work(); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const set = (change) => setPlan({ ...plan, ...change });
  const save = () => run(async () => {
    const { frequency, weekday, day, hour, enabled } = plan;
    take(await saveSchedule(dashboard.id, { frequency, weekday, day, hour, enabled, offset: -new Date().getTimezoneOffset(), recipients: plan.recipients.split(/[,;\s]+/).filter(Boolean) }));
    setNote("Schedule saved.");
  });
  return (
    <Dialog title="Email this dashboard" onClose={onClose} footer={plan && ready && (
      <>
        {saved && <button type="button" className="btn btn-outline-danger me-auto" disabled={busy} onClick={() => run(async () => { take(await deleteSchedule(dashboard.id)); setNote("Schedule removed."); })}>Remove</button>}
        {saved && <button type="button" className="btn btn-outline-primary" disabled={busy} onClick={() => run(async () => setNote((await sendReportNow(dashboard.id)).message))}>Send once now</button>}
        <button type="button" className="btn btn-primary" disabled={busy} onClick={save}>{busy ? "Working…" : "Save schedule"}</button>
      </>
    )}>
      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      {note && <div className="alert alert-success" role="status">{note}</div>}
      {!ready && <p>Email is not set up on this server. An administrator can do that in Platform settings.</p>}
      {plan && ready && (
        <>
          <p>The email has the current numbers and an Excel file with the data of every chart. It has a link to the dashboard while a share link is on.</p>
          <label className="ins-row"><span>Send to (up to 5 addresses, with commas)</span><input className="form-control" value={plan.recipients} onChange={(e) => set({ recipients: e.target.value })} /></label>
          <div className="d-flex gap-2 flex-wrap">
            <label className="ins-row flex-grow-1"><span>How often</span><select className="form-select" value={plan.frequency} onChange={(e) => set({ frequency: e.target.value })}><option value="daily">Every day</option><option value="weekly">Every week</option><option value="monthly">Every month</option></select></label>
            {plan.frequency === "weekly" && <label className="ins-row flex-grow-1"><span>On</span><select className="form-select" value={plan.weekday} onChange={(e) => set({ weekday: Number(e.target.value) })}>{WEEKDAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</select></label>}
            {plan.frequency === "monthly" && <label className="ins-row flex-grow-1"><span>On day</span><select className="form-select" value={plan.day} onChange={(e) => set({ day: Number(e.target.value) })}>{Array.from({ length: 31 }, (_, i) => <option key={i} value={i + 1}>{i + 1}</option>)}</select></label>}
            <label className="ins-row flex-grow-1"><span>At</span><select className="form-select" value={plan.hour} onChange={(e) => set({ hour: Number(e.target.value) })}>{Array.from({ length: 24 }, (_, i) => <option key={i} value={i}>{String(i).padStart(2, "0")}:00</option>)}</select></label>
          </div>
          <label className="ins-check"><input type="checkbox" checked={plan.enabled} onChange={(e) => set({ enabled: e.target.checked })} /> Turned on</label>
          {saved?.enabled && <p className="text-muted small mt-2 mb-0">Next email: {when(saved.next_run_at)}</p>}
          {saved?.last_error && <p className="text-danger small mt-1 mb-0">Last email failed: {saved.last_error}</p>}
        </>
      )}
    </Dialog>
  );
}
