import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  ArrowLeft,
  Check,
  CheckCircle,
  Code2,
  Copy,
  Globe,
  ListChecks,
  PencilLine,
  RefreshCw,
  ShieldCheck,
  Undo2,
  Wrench,
} from "lucide-react";

import { applyFix, generateFix, reopenFix, setFixPlatform } from "../services/fixService";
import Loading from "../components/Loading";
import EmptyState from "../components/EmptyState";
import CodeFixer from "../components/CodeFixer";
import PlatformGuide, { PlatformBar } from "../components/PlatformGuide";

const FILTERS = [
  ["todo", "To do"],
  ["code", "Code to paste"],
  ["steps", "Steps to follow"],
  ["done", "Done"],
];

const isDone = (fix) => fix.status === "approved";

function matches(fix, filter) {
  if (filter === "done") return isDone(fix);
  if (isDone(fix)) return false;
  return filter === "todo" || fix.kind === filter;
}

function severityBadgeClass(severity) {
  const val = String(severity || "Low").toLowerCase();
  if (val === "high" || val === "critical") return "text-bg-danger";
  if (val === "medium" || val === "warning") return "text-bg-warning";
  return "text-bg-light border text-primary";
}

function doneNote(fix) {
  const date = fix.approved_at
    ? ` on ${new Date(fix.approved_at).toLocaleDateString()}`
    : "";
  return fix.in_latest_audit
    ? `Marked as done${date}. Run a new audit to check it.`
    : `Marked as done${date}. The latest audit no longer finds this issue.`;
}

function FixCard({ fix, platformName, canEditCode, lastCode, onFixedCode, busy, copied, onCopy, onDone, onReopen }) {
  const done = isDone(fix);
  const isCode = fix.kind === "code";
  const pages = fix.target_pages || [];
  const total = fix.page_count || pages.length;
  // Code fixes show the platform's own methods; step fixes keep their steps below them.
  const guide = !done && fix.guide?.recommended ? fix.guide : null;
  const showGeneric = !isCode || !guide;

  return (
    <article className="fix-card">
      <div className="fix-card-top">
        <div className="fix-card-title-group">
          <div className="fix-card-icon">
            {isCode ? <Code2 size={18} /> : <ListChecks size={18} />}
          </div>

          <div style={{ minWidth: 0, flex: 1 }}>
            <h5>{fix.issue_title}</h5>

            <div className="fix-card-meta">
              <span
                className={`badge rounded-pill ${severityBadgeClass(fix.severity)}`}
              >
                {fix.severity}
              </span>
              <span className="fix-meta-pill">
                <Wrench size={13} />
                {fix.fix_type}
              </span>
              {total > 0 && (
                <span className="fix-meta-pill">
                  <Globe size={13} />
                  {total} {total === 1 ? "page" : "pages"}
                </span>
              )}
              {fix.needs_input && !done && (
                <span className="badge rounded-pill text-bg-warning d-inline-flex align-items-center gap-1">
                  <PencilLine size={12} />
                  Check or fill in before use
                </span>
              )}
            </div>

            {fix.found_again && !done && (
              <p className="text-danger small mb-2">
                You marked this as done, but the latest audit still finds it.
              </p>
            )}

            <p className="fix-card-desc">{fix.description}</p>

            {pages.length > 0 && (
              <div className="fix-card-pages">
                <strong>Pages:</strong> {pages.slice(0, 3).join(" · ")}
                {total > 3 ? ` (+${total - 3} more)` : ""}
              </div>
            )}
          </div>
        </div>

        <div className="fix-card-action">
          {done ? (
            <button
              type="button"
              className="btn btn-sm btn-outline-secondary px-3 py-2"
              disabled={busy}
              onClick={() => onReopen(fix.id)}
            >
              <Undo2 size={15} /> Undo
            </button>
          ) : (
            <button
              type="button"
              className="btn btn-sm btn-outline-primary px-3 py-2"
              disabled={busy}
              onClick={() => onDone(fix.id)}
            >
              <CheckCircle size={15} /> {busy ? "Saving..." : "Mark as done"}
            </button>
          )}
        </div>
      </div>

      {guide && <PlatformGuide guide={guide} platformName={platformName} />}

      {!done && canEditCode && fix.paste_target && (
        <CodeFixer fix={fix} lastCode={lastCode} onFixed={onFixedCode} />
      )}

      <div className={`fix-diff-grid ${fix.before && showGeneric ? "" : "single"}`}>
        {fix.before && (
          <div className="fix-diff-box before">
            <div className="fix-diff-head">
              {fix.before_is_code ? "On your website now" : "What the audit found"}
            </div>
            <pre className="fix-diff-code">{fix.before}</pre>
          </div>
        )}

        {showGeneric && <div className="fix-diff-box after">
          <div className="fix-diff-head d-flex align-items-center justify-content-between gap-2">
            <span>{isCode ? "Use this code" : "What to do"}</span>
            {isCode && (
              <button
                type="button"
                className="btn btn-sm btn-success py-0 px-2 d-inline-flex align-items-center gap-1"
                onClick={() => onCopy(fix)}
              >
                {copied ? <Check size={13} /> : <Copy size={13} />}
                {copied ? "Copied" : "Copy"}
              </button>
            )}
          </div>
          <pre className="fix-diff-code">{fix.after}</pre>
        </div>}
      </div>

      {((isCode && fix.where && showGeneric) || done) && (
        <div className="fix-card-foot">
          {isCode && fix.where && showGeneric && (
            <span>
              <strong>Where to put it:</strong> {fix.where}
            </span>
          )}
          {done && <span className="text-success">{doneNote(fix)}</span>}
        </div>
      )}
    </article>
  );
}

export default function Fixes() {
  const { websiteId } = useParams();

  const [items, setItems] = useState([]);
  const [auditedAt, setAuditedAt] = useState(null);
  const [platform, setPlatform] = useState(null);
  const [savingPlatform, setSavingPlatform] = useState(false);
  const [noAudit, setNoAudit] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState("");
  const [copiedId, setCopiedId] = useState("");
  const [filter, setFilter] = useState("todo");
  // The newest fixed code of each page, so the next fix can continue from it. Kept in this tab only.
  const [lastCode, setLastCode] = useState({});

  // Fixes are free to make, so they are brought up to date on every visit.
  const load = useCallback(async () => {
    setError("");
    try {
      const data = await generateFix({ website_id: websiteId });
      setItems(data?.fixes || []);
      setAuditedAt(data?.audited_at || null);
      setPlatform(data?.platform || null);
      setNoAudit(false);
    } catch (err) {
      if (
        err.response?.status === 404 &&
        /analyse the website/i.test(err.message)
      ) {
        setNoAudit(true);
      } else {
        setError(err.message);
      }
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [websiteId]);

  useEffect(() => {
    setLoading(true);
    load();
  }, [load]);

  const change = async (action, id) => {
    setBusyId(id);
    setError("");
    try {
      const { fix } = await action(id);
      setItems((all) => all.map((item) => (item.id === id ? { ...item, ...fix } : item)));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusyId("");
    }
  };

  const changePlatform = async (id) => {
    setSavingPlatform(true);
    setError("");
    try {
      await setFixPlatform(websiteId, id);
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setSavingPlatform(false);
    }
  };

  const copy = async (fix) => {
    try {
      await navigator.clipboard.writeText(fix.after);
      setCopiedId(fix.id);
      setTimeout(
        () => setCopiedId((id) => (id === fix.id ? "" : id)),
        2000
      );
    } catch {
      setError("Your browser blocked copying. Select the code and press Ctrl+C.");
    }
  };

  if (loading) {
    return <Loading label="Preparing your fixes..." />;
  }

  const visible = items.filter((fix) => matches(fix, filter));
  const doneCount = items.filter(isDone).length;

  return (
    <div className="fade-in">
      <div className="page-heading">
        <div>
          <span className="eyebrow">FREE, NO AI CREDITS USED</span>
          <h2>Ready-made code fixes</h2>
          <p>
            Code and steps for the issues in your latest audit
            {auditedAt ? ` (${new Date(auditedAt).toLocaleString()})` : ""}.
          </p>
        </div>

        <div className="d-flex flex-wrap align-items-center gap-2">
          <Link
            to={`/analysis/${websiteId}`}
            className="btn btn-sm btn-outline-secondary px-3 py-2"
          >
            <ArrowLeft size={14} />
            Back
          </Link>

          <button
            type="button"
            className="btn btn-sm btn-outline-secondary px-3 py-2"
            onClick={() => {
              setRefreshing(true);
              load();
            }}
            disabled={refreshing || Boolean(busyId)}
          >
            <RefreshCw size={14} />
            {refreshing ? "Refreshing..." : "Refresh"}
          </button>
        </div>
      </div>

      {error && <div className="alert alert-warning mb-3">{error}</div>}

      {noAudit ? (
        <section className="content-panel text-center pb-4">
          <EmptyState
            title="No audit yet"
            description="Run an audit first. The fixes are made from its results."
          />
          <Link to={`/analysis/${websiteId}`} className="btn btn-sm btn-primary px-3 py-2">
            Go to the audit
          </Link>
        </section>
      ) : (
        <>
          <PlatformBar platform={platform} saving={savingPlatform} onChange={changePlatform} />

          <div className="fixes-notice">
            <div className="d-flex align-items-center gap-2">
              <ShieldCheck size={18} className="text-primary flex-shrink-0" />
              <span>
                SEOPilot does not change your website. Copy the code, replace
                any text in [brackets], add it to your website, then run a new
                audit.
              </span>
            </div>

            {items.length > 0 && (
              <div className="fixes-counters">
                <span className="fixes-counter-pill pending">
                  {items.length - doneCount} to do
                </span>
                <span className="fixes-counter-pill approved">
                  {doneCount} done
                </span>
              </div>
            )}
          </div>

          {items.length > 0 && (
            <div
              className="d-flex flex-wrap gap-2 mb-3"
              role="group"
              aria-label="Filter fixes"
            >
              {FILTERS.map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  aria-pressed={filter === value}
                  className={`btn btn-sm ${
                    filter === value ? "btn-primary" : "btn-outline-secondary"
                  }`}
                  onClick={() => setFilter(value)}
                >
                  {label} ({items.filter((f) => matches(f, value)).length})
                </button>
              ))}
            </div>
          )}

          {visible.length > 0 ? (
            <div className="fixes-stack">
              {visible.map((fix) => (
                <FixCard
                  key={fix.id}
                  fix={fix}
                  platformName={platform?.name}
                  canEditCode={!platform?.id || platform.has_source}
                  lastCode={lastCode}
                  onFixedCode={(place, code) => setLastCode((all) => ({ ...all, [place]: code }))}
                  busy={busyId === fix.id}
                  copied={copiedId === fix.id}
                  onCopy={copy}
                  onDone={(id) => change(applyFix, id)}
                  onReopen={(id) => change(reopenFix, id)}
                />
              ))}
            </div>
          ) : (
            !error && (
              <section className="content-panel">
                <EmptyState
                  title={items.length ? "Nothing in this list" : "No issues to fix"}
                  description={
                    items.length
                      ? "Choose another list above."
                      : "Your latest audit did not find any issues."
                  }
                />
              </section>
            )
          )}
        </>
      )}
    </div>
  );
}
