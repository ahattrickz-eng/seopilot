import { useCallback, useEffect, useRef, useState } from "react";

import { disconnectGoogle, finishGoogle, getGoogleAccounts, getGoogleChoices, startGoogle } from "../../services/insightsService";
import "../../styles/insights.css";

const CHANNEL = "insights-google";

function GoogleMark() {
  return (
    <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true">
      <path fill="#EA4335" d="M24 9.5c3.5 0 6.6 1.2 9.1 3.6l6.8-6.8C35.8 2.4 30.3 0 24 0 14.6 0 6.5 5.4 2.6 13.2l7.9 6.2C12.4 13.7 17.7 9.5 24 9.5z" />
      <path fill="#4285F4" d="M47 24.6c0-1.6-.2-3.1-.4-4.6H24v9h12.9c-.6 3-2.2 5.5-4.8 7.2l7.7 6C44.4 38 47 32 47 24.6z" />
      <path fill="#FBBC05" d="M10.5 28.6a14.5 14.5 0 0 1 0-9.2l-7.9-6.2a24 24 0 0 0 0 21.6l7.9-6.2z" />
      <path fill="#34A853" d="M24 48c6.5 0 11.9-2.1 15.9-5.8l-7.7-6c-2.2 1.5-5 2.3-8.2 2.3-6.3 0-11.6-4.2-13.5-9.9l-7.9 6.2C6.5 42.6 14.6 48 24 48z" />
    </svg>
  );
}

/** Which Google account to use, and what to read from it. A pasted key stays possible. */
export default function GoogleFields({ connector, fields, value, onChange, saved, children }) {
  const [state, setState] = useState(null); // { ready, accounts }
  const [choices, setChoices] = useState(null);
  const [byKey, setByKey] = useState(saved.includes("key") && !value.account);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const latest = useRef(null);
  latest.current = { value, onChange };
  const lookup = fields.find((f) => f.lookup);
  const set = (change) => latest.current.onChange({ ...latest.current.value, ...change });

  const load = useCallback(() => getGoogleAccounts().then(setState).catch((e) => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);

  const usable = state?.accounts.filter((a) => a.scopes.includes(connector.scope)) || [];
  const account = usable.some((a) => a.id === value.account) ? value.account : "";
  useEffect(() => { // one account: no need to ask
    if (!byKey && !account && usable.length) set({ account: usable[0].id });
  }); // eslint-disable-line react-hooks/exhaustive-deps

  const accessId = !byKey && account;
  const [round, setRound] = useState(0);
  useEffect(() => {
    setChoices(null);
    if (!accessId) return undefined;
    let alive = true;
    setError("");
    getGoogleChoices(accessId, connector.id).then((list) => {
      if (!alive) return;
      setChoices(list);
      const now = latest.current.value[lookup.key];
      if (!list.some((c) => c.value === now) && list.length && !now) set({ [lookup.key]: list[0].value });
    }).catch((e) => { if (alive) { setChoices([]); setError(e.message); } });
    return () => { alive = false; };
  }, [accessId, connector.id, lookup.key, round]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { // the sign-in window reports back here
    const channel = new BroadcastChannel(CHANNEL);
    channel.onmessage = async ({ data }) => {
      setBusy(false);
      setError(data.error || "");
      if (!data.account) return;
      await load();
      set({ account: data.account.id, key: "", [lookup.key]: "" });
      setRound((n) => n + 1);
    };
    return () => channel.close();
  }, [load, lookup.key]); // eslint-disable-line react-hooks/exhaustive-deps

  const signIn = async () => {
    setError("");
    const popup = window.open("", "google-sign-in", "width=520,height=700"); // before any waiting, or the browser blocks it
    if (!popup) { setError("The browser blocked the sign-in window. Allow pop-ups for this website and try again"); return; }
    setBusy(true);
    try { popup.location.href = await startGoogle(connector.id); } catch (e) { popup.close(); setBusy(false); setError(e.message); }
  };
  const disconnect = async () => {
    setError("");
    try { await disconnectGoogle(account); set({ account: "", [lookup.key]: "" }); await load(); } catch (e) { setError(e.message); }
  };
  const swap = (key) => { setByKey(key); setError(""); set(key ? { account: "", [lookup.key]: "" } : { key: "", [lookup.key]: "" }); };

  const plain = fields.filter((f) => f.type !== "google_account" && f.key !== "key" && f !== lookup);
  return (
    <>
      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      {byKey ? (
        <>
          {children(fields.filter((f) => f.key === "key" || f === lookup).map((f) => (f.key === "key" ? { ...f, required: true } : f)))}
          <button type="button" className="ins-add mb-3" onClick={() => swap(false)}>Use Sign in with Google instead</button>
        </>
      ) : (
        <>
          <div className="ins-row">
            <span>Google account</span>
            {usable.length > 0 && (
              <div className="ins-field">
                <select className="form-select" aria-label="Google account" value={account} onChange={(e) => set({ account: e.target.value, [lookup.key]: "" })}>
                  {usable.map((a) => <option key={a.id} value={a.id}>{a.email}</option>)}
                </select>
                <button type="button" className="ins-add" onClick={disconnect}>Disconnect</button>
              </div>
            )}
            <button type="button" className="ins-google" disabled={!state?.ready} onClick={signIn}><GoogleMark /> {usable.length ? "Use another account" : "Sign in with Google"}</button>
            {busy && <small role="status">Finish the sign-in in the window that opened.</small>}
            {state && !state.ready && <small>Google sign-in is not set up yet. An administrator adds it in Platform settings, under Google sign-in.</small>}
            {state?.ready && <small>SEO Pilot only reads your data. It never changes anything in your Google account.</small>}
          </div>
          {accessId && (
            <label className="ins-row">
              <span>{lookup.label}</span>
              {!choices ? <small role="status">Loading the list from Google…</small> : choices.length ? (
                <select className="form-select" value={value[lookup.key] || ""} required onChange={(e) => set({ [lookup.key]: e.target.value })}>
                  <option value="">Choose</option>
                  {!choices.some((c) => c.value === value[lookup.key]) && value[lookup.key] && <option value={value[lookup.key]}>{value[lookup.key]}</option>}
                  {choices.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
                </select>
              ) : !error && <small>This Google account has nothing to show here. Use another account.</small>}
            </label>
          )}
          <button type="button" className="ins-add mb-3" onClick={() => swap(true)}>Use a service account key instead</button>
        </>
      )}
      {children(plain)}
    </>
  );
}

/** Google sends people back to this page, inside the sign-in window. */
export function GoogleReturn() {
  const [text, setText] = useState("Connecting your Google account…");
  const done = useRef(false);
  useEffect(() => {
    if (done.current) return; // the code works only once
    done.current = true;
    const params = new URLSearchParams(window.location.search);
    window.history.replaceState(null, "", window.location.pathname); // keep the code out of the history
    const report = (message, words) => {
      const channel = new BroadcastChannel(CHANNEL);
      channel.postMessage(message);
      channel.close();
      setText(words);
      if (message.account) setTimeout(() => window.close(), 600);
    };
    if (!params.get("code") || !params.get("state")) {
      const error = params.get("error") === "access_denied" ? "The Google sign-in was canceled" : "Google did not finish the sign-in. Try again";
      report({ error }, `${error}. You can close this window.`);
      return;
    }
    finishGoogle(params.get("state"), params.get("code"))
      .then((account) => report({ account }, `${account.email} is connected. You can close this window.`))
      .catch((e) => report({ error: e.message }, `${e.message}. You can close this window.`));
  }, []);
  return <main className="ins-shared"><div className="content-panel ins-start"><h5>Google sign-in</h5><p role="status">{text}</p></div></main>;
}
