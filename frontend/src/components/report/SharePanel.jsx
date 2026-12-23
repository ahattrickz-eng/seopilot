import { useEffect, useRef, useState } from "react";
import { Check, Copy, ExternalLink, Link2, Mail, MessageCircle } from "lucide-react";

import { createReportShare, getReportShare, stopReportShare } from "../../services/seoService";
import { Card, dateTime } from "./ReportParts";

const ONLY_THIS_PC = /^(localhost|127\.|\[::1\]|0\.0\.0\.0)/i;

/** Create, copy, send and turn off the public link of one audit. */
export default function SharePanel({ report }) {
  const [share, setShare] = useState(null);
  const [days, setDays] = useState("30");
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const field = useRef(null);

  useEffect(() => {
    let active = true;
    setBusy(true);
    setShare(null);
    setError("");
    getReportShare(report.id)
      .then((d) => active && setShare(d.share))
      .catch((e) => active && setError(e.message || "Unable to load the link."))
      .finally(() => active && setBusy(false));
    return () => {
      active = false;
    };
  }, [report.id]);

  const run = async (action) => {
    setBusy(true);
    setError("");
    setCopied(false);
    try {
      setShare((await action()).share);
    } catch (e) {
      setError(e.message || "That did not work. Please try again.");
    } finally {
      setBusy(false);
    }
  };

  const open = share?.status === "active";
  const url = open ? `${window.location.origin}/shared/${share.token}` : "";
  const message = `SEO report for ${report.website_url}: ${url}`;

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(url);
    } catch {
      // The clipboard needs https or localhost: fall back to selecting the text
      field.current?.select();
      if (!document.execCommand("copy")) {
        setError("Copy is blocked by your browser. Select the link and copy it yourself.");
        return;
      }
    }
    setCopied(true);
    setTimeout(() => setCopied(false), 2500);
  };

  const choice = (
    <label className="rpt-control-pill m-0">
      <span>Link works for:</span>
      <select value={days} disabled={busy} onChange={(e) => setDays(e.target.value)}>
        <option value="7">7 days</option>
        <option value="30">30 days</option>
        <option value="90">90 days</option>
        <option value="">No end date</option>
      </select>
    </label>
  );
  const save = () => run(() => createReportShare(report.id, days ? Number(days) : null));

  return (
    <Card
      icon={Link2}
      title="Share this report"
      note="Anyone with the link can view this audit without signing in. They cannot change anything or see your account."
      actions={
        share && (
          <span className="rpt-tag" style={{ "--tag": open ? "#1e8e3e" : "#d93025" }}>
            {open ? "Link is on" : "Link expired"}
          </span>
        )
      }
    >
      {error && (
        <div className="alert alert-warning py-2" role="alert">
          {error}
        </div>
      )}

      {open ? (
        <>
          <div className="rpt-share-row">
            <input
              ref={field}
              readOnly
              value={url}
              aria-label="Report link"
              className="form-control form-control-sm"
              onFocus={(e) => e.target.select()}
            />
            <button type="button" className="btn btn-sm btn-primary" onClick={copy}>
              {copied ? <Check size={13} /> : <Copy size={13} />} {copied ? "Copied" : "Copy link"}
            </button>
          </div>

          <div className="rpt-share-row">
            <a className="btn btn-sm btn-outline-secondary" href={`https://wa.me/?text=${encodeURIComponent(message)}`} target="_blank" rel="noopener noreferrer">
              <MessageCircle size={13} /> WhatsApp
            </a>
            <a
              className="btn btn-sm btn-outline-secondary"
              href={`mailto:?subject=${encodeURIComponent(`SEO report for ${report.website_url}`)}&body=${encodeURIComponent(message)}`}
            >
              <Mail size={13} /> Email
            </a>
            <a className="btn btn-sm btn-outline-secondary" href={url} target="_blank" rel="noopener noreferrer">
              <ExternalLink size={13} /> Open
            </a>
          </div>

          <p className="rpt-muted">
            {share.expires_at ? `Works until ${dateTime(share.expires_at)}` : "No end date"} · Opened {share.views} time
            {share.views === 1 ? "" : "s"}
            {share.last_viewed_at && `, last on ${dateTime(share.last_viewed_at)}`}
          </p>

          {ONLY_THIS_PC.test(window.location.hostname) && (
            <p className="rpt-share-warn">
              This link starts with “{window.location.host}”, so it opens only on this computer. Put SEO Pilot online and
              open it from its web address, then the link will work for everyone.
            </p>
          )}

          <div className="rpt-share-row">
            {choice}
            <button type="button" className="btn btn-sm btn-outline-primary" disabled={busy} onClick={save}>
              Change end date
            </button>
            <button type="button" className="btn btn-sm btn-outline-danger" disabled={busy} onClick={() => run(() => stopReportShare(report.id))}>
              Turn off link
            </button>
          </div>
        </>
      ) : (
        <div className="rpt-share-row">
          {choice}
          <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={save}>
            <Link2 size={13} /> {share ? "Create new link" : "Create link"}
          </button>
        </div>
      )}
    </Card>
  );
}
