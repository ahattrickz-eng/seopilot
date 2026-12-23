import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Calendar,
  Download,
  ExternalLink,
  FileText,
  Globe,
  KeyRound,
  Layers,
  ListChecks,
  Share2,
  TrendingUp,
} from "lucide-react";

import {
  buildKeywords,
  issueFix,
  issuePageCount,
  issuePages,
  moduleResults,
  offPageSignals,
  SEVERITIES,
  shortPath,
  socialProfiles,
} from "../../utils/reportData";
import { buildDatasets, downloadCsv } from "../../utils/reportCsv";
import { OPTIMIZATION_MODULES } from "../../utils/optimizationModules";
import { Card, DataTable, dateTime, scoreColor, SeverityTag, ValueBar } from "./ReportParts";

function PageLink({ url, full }) {
  // Crawled addresses come from the audited site: only open real web links
  if (!/^https?:\/\//i.test(url || "")) return <span className="text-break">{url || "—"}</span>;
  return (
    <a href={url} target="_blank" rel="noopener noreferrer" className="rpt-link" title={url}>
      {full ? url : shortPath(url)} <ExternalLink size={11} aria-hidden="true" />
    </a>
  );
}

/* ---------- Trend ---------- */

function TrendLine({ data, dataKey, name, color, domain }) {
  const tick = { fontSize: 11, fill: "#5f6368" };
  return (
    <div>
      <p className="rpt-chart-title">{name}</p>
      <div style={{ width: "100%", height: 150 }}>
        <ResponsiveContainer>
          <LineChart data={data} syncId="audit-trend" margin={{ top: 8, right: 18, left: -18, bottom: 0 }}>
            <CartesianGrid stroke="#e8eaed" vertical={false} />
            <XAxis
              dataKey="id"
              tick={tick}
              minTickGap={24}
              axisLine={{ stroke: "#dadce0" }}
              tickLine={false}
              tickFormatter={(id) => {
                const d = data.find((r) => r.id === id);
                return d ? new Date(d.created_at).toLocaleDateString(undefined, { day: "numeric", month: "short" }) : "";
              }}
            />
            <YAxis domain={domain} allowDecimals={false} tick={tick} axisLine={false} tickLine={false} />
            <Tooltip labelFormatter={(id) => dateTime(data.find((r) => r.id === id)?.created_at)} />
            <Line type="linear" dataKey={dataKey} name={name} stroke={color} strokeWidth={2} dot={{ r: 4, fill: color, stroke: "#fff", strokeWidth: 2 }} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

export function TrendCard({ history }) {
  return (
    <Card icon={TrendingUp} title="Change over time" note={`${history.length} saved audit${history.length === 1 ? "" : "s"}`}>
      {history.length === 0 ? (
        <div className="empty-state py-4">No audits in these dates.</div>
      ) : (
        <>
          <TrendLine data={history} dataKey="score" name="SEO score (out of 100)" color="#1a73e8" domain={[0, 100]} />
          <TrendLine data={history} dataKey="seo_errors" name="SEO issues found" color="#c5221f" domain={[0, "auto"]} />
        </>
      )}
    </Card>
  );
}

/* ---------- Optimization modules ---------- */

const CHECK_RESULT = {
  fail: ["Failed", "#d93025", 0],
  warn: ["Needs work", "#e37400", 1],
  info: ["Info", "#5f6368", 2],
  pass: ["Passed", "#1e8e3e", 3],
};

export function ModulesSection({ report, websiteId, isLatest }) {
  const modules = moduleResults(report);
  const [moduleId, setModuleId] = useState("All");
  const ran = new Set(modules.map((m) => m.id));
  const notRun = OPTIMIZATION_MODULES.filter((m) => !ran.has(m.id));
  const chosen = ran.has(moduleId) ? moduleId : "All";

  const checks = useMemo(
    () =>
      modules
        .filter((m) => chosen === "All" || m.id === chosen)
        .flatMap((m) => m.checks.map((c, i) => ({ ...c, rowId: `${m.id}-${c.id || i}`, module: m.short || m.id }))),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [report, chosen]
  );

  if (!modules.length) {
    return (
      <Card icon={Layers} title="Optimization modules">
        <div className="empty-state py-4">
          This audit was run without modules. Run a new audit and choose SEO, GEO, AEO or others to see them here.
        </div>
      </Card>
    );
  }

  return (
    <>
      <div className="rpt-module-grid">
        {modules.map((m) => {
          const usable = m.applicable !== false && m.score != null;
          const passed = m.passed || 0;
          const total = passed + (m.warnings || 0) + (m.failed || 0);
          return (
            <button
              key={m.id}
              type="button"
              className={`rpt-module ${chosen === m.id ? "is-on" : ""}`}
              aria-pressed={chosen === m.id}
              onClick={() => setModuleId(chosen === m.id ? "All" : m.id)}
            >
              <strong>{m.short || m.id}</strong>
              <small>{m.name}</small>
              <ValueBar value={usable ? m.score : null} color={scoreColor(m.score)} />
              <small>{usable ? `Grade ${m.grade} · ${passed} of ${total} checks passed` : "Not needed for this site"}</small>
            </button>
          );
        })}
      </div>

      <Card
        icon={ListChecks}
        title="Module checks"
        note={
          notRun.length
            ? `Not part of this audit: ${notRun.map((m) => m.short).join(", ")}. Choose them in your next audit to include them.`
            : "All modules are part of this audit."
        }
        actions={
          isLatest && (
            <Link to={`/modules/${websiteId}`} className="btn btn-sm btn-outline-primary">
              Open modules
            </Link>
          )
        }
      >
        <DataTable
          rows={checks}
          rowKey={(c) => c.rowId}
          sort={{ key: "status", dir: "asc" }}
          searchText={(c) => `${c.module} ${c.title} ${c.detail}`}
          placeholder="Search checks"
          empty="No checks to show."
          tools={
            <label className="rpt-control-pill m-0">
              <span>Module:</span>
              <select value={chosen} onChange={(e) => setModuleId(e.target.value)}>
                <option value="All">All</option>
                {modules.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.short || m.id}
                  </option>
                ))}
              </select>
            </label>
          }
          columns={[
            { key: "module", label: "Module" },
            { key: "title", label: "Check", width: 180, render: (c) => <strong>{c.title}</strong> },
            {
              key: "status",
              label: "Result",
              value: (c) => CHECK_RESULT[c.status]?.[2] ?? 2,
              render: (c) => {
                const [label, color] = CHECK_RESULT[c.status] || CHECK_RESULT.info;
                return (
                  <span className="rpt-tag" style={{ "--tag": color }}>
                    {label}
                  </span>
                );
              },
            },
            { key: "detail", label: "What we found", width: 220, sort: false },
            { key: "fix", label: "How to fix", width: 260, sort: false, render: (c) => (c.status === "pass" ? "—" : c.fix || "—") },
          ]}
        />
      </Card>
    </>
  );
}

/* ---------- Issues and fixes ---------- */

export function IssuesSection({ issues, websiteId, isLatest }) {
  return (
    <Card
      icon={ListChecks}
      title="All issues and how to fix them"
      note={`${issues.length} issue${issues.length === 1 ? "" : "s"}`}
      actions={
        isLatest && (
          <div className="d-flex gap-2">
            <Link to={`/fixes/${websiteId}`} className="btn btn-sm btn-outline-primary">
              Ready-made code fixes
            </Link>
            <Link to={`/issues/${websiteId}`} className="btn btn-sm btn-outline-secondary">
              Issue details
            </Link>
          </div>
        )
      }
    >
      <DataTable
        rows={issues}
        sort={{ key: "severity", dir: "asc" }}
        searchText={(i) => `${i.title} ${i.category} ${issuePages(i).join(" ")}`}
        placeholder="Search issue or URL"
        empty="No issues match your filters."
        columns={[
          {
            key: "title",
            label: "Issue",
            width: 230,
            render: (i) => (
              <>
                <strong>{i.title}</strong>
                <div className="rpt-muted">{i.explanation || i.description}</div>
              </>
            ),
          },
          {
            key: "severity",
            label: "Severity",
            value: (i) => (SEVERITIES.includes(i.severity) ? SEVERITIES.indexOf(i.severity) : 9),
            render: (i) => <SeverityTag level={i.severity} />,
          },
          { key: "category", label: "Category", width: 110 },
          {
            key: "pages",
            label: "Pages",
            value: issuePageCount,
            render: (i) => {
              const urls = issuePages(i);
              if (!urls.length) return "Whole site";
              return (
                <details className="rpt-details">
                  <summary>{issuePageCount(i)}</summary>
                  <ul>
                    {urls.map((u) => (
                      <li key={u}>
                        <PageLink url={u} />
                      </li>
                    ))}
                  </ul>
                </details>
              );
            },
          },
          {
            key: "fix",
            label: "How to fix",
            width: 280,
            sort: false,
            render: (i) => (
              <>
                {issueFix(i) || "—"}
                {i.current_value && <div className="rpt-muted text-break">Found: {String(i.current_value).slice(0, 160)}</div>}
              </>
            ),
          },
        ]}
      />
    </Card>
  );
}

/* ---------- Pages ---------- */

const flag = (v) => (v == null ? "—" : v ? "Yes" : "No");
const ms = (v) => (v == null ? "—" : `${v} ms`);
const whenOpened = (read) => (p) => (p.opened ? read(p) : null);

function pageColumns(view) {
  const url = { key: "url", label: "Page", width: 190, render: (p) => <PageLink url={p.url} /> };
  const status = {
    key: "status_code",
    label: "Status",
    render: (p) => (
      <span className="rpt-tag" style={{ "--tag": p.opened ? "#1e8e3e" : "#d93025" }}>
        {p.status_code || "No reply"}
      </span>
    ),
  };
  // Content facts of an error page say nothing about the site, so they show as "—"
  const fact = (key, label, render) => ({
    key,
    label,
    value: whenOpened((p) => p[key]),
    render: (p) => (p.opened && p[key] != null ? (render ? render(p) : p[key]) : "—"),
  });
  const length = (key, label, text) =>
    fact(key, label, (p) => <span title={p[text]}>{p[key] ? `${p[key]} letters` : "Missing"}</span>);

  if (view === "speed") {
    return [
      url,
      status,
      { key: "ttfb_ms", label: "Server reply", render: (p) => ms(p.ttfb_ms) },
      { key: "load_time_ms", label: "Page download", render: (p) => ms(p.load_time_ms) },
      { key: "html_size_kb", label: "HTML size", render: (p) => (p.html_size_kb == null ? "—" : `${p.html_size_kb} KB`) },
      { key: "redirect_hops", label: "Redirects" },
      { key: "depth", label: "Clicks from home" },
    ];
  }
  if (view === "content") {
    return [
      url,
      { ...fact("title", "Title", (p) => p.title || "Missing"), width: 190 },
      length("title_length", "Title length", "title"),
      length("meta_description_length", "Meta description", "meta_description"),
      fact("h1_count", "H1"),
      fact("h2_count", "H2"),
      fact("word_count", "Words"),
    ];
  }
  if (view === "links") {
    return [
      url,
      fact("images_count", "Images"),
      fact("missing_alt_count", "Images without alt"),
      fact("internal_links_count", "Internal links"),
      fact("external_links_count", "External links"),
      fact("has_schema", "Schema", (p) => flag(p.has_schema)),
      fact("has_og", "Social tags", (p) => flag(p.has_og)),
      fact("has_viewport", "Mobile ready", (p) => flag(p.has_viewport)),
      fact("is_noindex", "Hidden from Google", (p) => flag(p.is_noindex)),
    ];
  }
  return [
    url,
    status,
    { ...fact("score", "Score", (p) => <ValueBar value={p.score} color={scoreColor(p.score)} />), width: 110 },
    { key: "issues_shown", label: "Issues", render: (p) => <strong>{p.issues_shown}</strong> },
    {
      key: "matched",
      label: "Issues on this page",
      width: 280,
      sort: false,
      render: (p) =>
        p.matched.length ? (
          <div className="d-flex flex-wrap gap-1">
            {p.matched.slice(0, 3).map((i) => (
              <span key={`${i.title}-${i.severity}`} className="rpt-chip">
                {i.title}
              </span>
            ))}
            {p.matched.length > 3 && <span className="rpt-muted">+{p.matched.length - 3} more</span>}
          </div>
        ) : (
          "—"
        ),
    },
  ];
}

const PAGE_VIEWS = [
  ["health", "Health"],
  ["content", "Content"],
  ["speed", "Speed"],
  ["links", "Images and links"],
];

export function PagesSection({ rows, pages, total, filtered }) {
  const [view, setView] = useState("health");
  const columns = useMemo(() => pageColumns(view), [view]);
  const shown = useMemo(() => (filtered ? rows.filter((r) => r.matched.length) : rows), [rows, filtered]);
  const keywords = useMemo(() => buildKeywords(pages), [pages]);

  return (
    <>
      <Card
        icon={FileText}
        title="Pages"
        note={
          total > pages.length
            ? `Showing the first ${pages.length} of ${total} crawled pages`
            : `${shown.length} page${shown.length === 1 ? "" : "s"}${filtered ? " match your filters" : ""}`
        }
        actions={
          <div className="btn-group btn-group-sm" role="group" aria-label="Page data">
            {PAGE_VIEWS.map(([id, label]) => (
              <button
                key={id}
                type="button"
                className={`btn ${view === id ? "btn-primary" : "btn-outline-secondary"}`}
                aria-pressed={view === id}
                onClick={() => setView(id)}
              >
                {label}
              </button>
            ))}
          </div>
        }
      >
        <DataTable
          key={view}
          rows={shown}
          columns={columns}
          rowKey={(p) => p.id || p.url}
          sort={
            view === "health"
              ? { key: "issues_shown", dir: "desc" }
              : view === "speed"
              ? { key: "ttfb_ms", dir: "desc" }
              : { key: "url", dir: "asc" }
          }
          searchText={(p) => `${p.url} ${p.title || ""} ${p.matched.map((i) => i.title).join(" ")}`}
          placeholder="Search page or issue"
          empty={pages.length ? "No pages match your filters." : "No page data was saved for this audit."}
        />
      </Card>

      <Card
        icon={KeyRound}
        title="Words your site uses most"
        note="Counted from the text of your pages. These are not Google rankings."
      >
        <DataTable
          rows={keywords}
          rowKey={(k) => k.keyword}
          sort={{ key: "uses", dir: "desc" }}
          searchText={(k) => k.keyword}
          placeholder="Search word"
          empty="No words were found on the crawled pages."
          columns={[
            { key: "keyword", label: "Word", render: (k) => <strong>{k.keyword}</strong> },
            { key: "uses", label: "Times used", width: 150, render: (k) => <ValueBar value={k.uses} max={keywords[0]?.uses} /> },
            { key: "pages", label: "Pages using it" },
            { key: "topPage", label: "Used most on", width: 190, render: (k) => <PageLink url={k.topPage} /> },
          ]}
        />
      </Card>
    </>
  );
}

/* ---------- Off-page and local ---------- */

const SIGNAL = {
  good: ["Good", "#1e8e3e"],
  bad: ["Fix", "#d93025"],
  info: ["Info", "#5f6368"],
};

export function OffPageSection({ report }) {
  const signals = offPageSignals(report);
  const groups = [...new Set(signals.map((s) => s.group))];
  const profiles = socialProfiles(report);

  return (
    <>
      <div className="rpt-columns">
        {groups.map((g) => {
          const rows = signals.filter((s) => s.group === g);
          const linked = rows.some((s) => s.status !== "off");
          return (
            <Card key={g} icon={Globe} title={g}>
              {linked ? (
                <table className="rpt-table">
                  <tbody>
                    {rows.map((s) => (
                      <tr key={s.name}>
                        <td>{s.name}</td>
                        <td className="text-break">
                          {s.status === "off" ? <span className="text-muted">Not connected</span> : <strong>{s.value}</strong>}
                        </td>
                        <td className="text-end">
                          {SIGNAL[s.status] && (
                            <span className="rpt-tag" style={{ "--tag": SIGNAL[s.status][1] }}>
                              {SIGNAL[s.status][0]}
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <p className="text-muted mb-0">
                  No data for this audit. These numbers come from an outside service that gave us none, so they are left
                  empty instead of guessed: {rows.map((s) => s.name).join(", ")}.
                </p>
              )}
            </Card>
          );
        })}
      </div>

      <Card icon={Share2} title="Social profiles" note="Profile links found on your pages">
        <DataTable
          rows={profiles}
          empty="No social profile links were found on the site."
          columns={[
            { key: "platform", label: "Platform", render: (p) => <strong>{p.platform}</strong> },
            { key: "url", label: "Link", width: 220, sort: false, render: (p) => <PageLink url={p.url} full /> },
            {
              key: "is_broken",
              label: "Status",
              value: (p) => (p.is_broken ? 1 : 0),
              render: (p) => (
                <span className="rpt-tag" style={{ "--tag": p.is_broken ? "#d93025" : "#1e8e3e" }}>
                  {p.is_broken ? `Broken${p.status_code ? ` (${p.status_code})` : ""}` : "Working"}
                </span>
              ),
            },
          ]}
        />
      </Card>
    </>
  );
}

/* ---------- History and data files ---------- */

export function HistorySection({ history, currentId, busy, onOpen }) {
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");

  const shown = useMemo(() => {
    const start = from ? new Date(`${from}T00:00:00`).getTime() : -Infinity;
    const end = to ? new Date(`${to}T23:59:59.999`).getTime() : Infinity;
    return history.filter((h) => {
      const t = new Date(h.created_at || 0).getTime();
      return t >= start && t <= end;
    });
  }, [history, from, to]);

  const dateInput = (label, value, set) => (
    <label className="rpt-control-pill m-0">
      <span>{label}</span>
      <input type="date" value={value} onChange={(e) => set(e.target.value)} />
    </label>
  );

  return (
    <>
      <TrendCard history={shown} />
      <Card icon={Calendar} title="Saved audits" note="Open any audit to see the full report as it was that day">
        <DataTable
          rows={shown}
          rowKey={(h) => h.id}
          sort={{ key: "created_at", dir: "desc" }}
          empty="No audits in these dates."
          highlight={(h) => h.id === currentId}
          tools={
            <>
              {dateInput("From:", from, setFrom)}
              {dateInput("To:", to, setTo)}
              {(from || to) && (
                <button type="button" className="btn btn-sm btn-link p-0" onClick={() => { setFrom(""); setTo(""); }}>
                  Clear dates
                </button>
              )}
            </>
          }
          columns={[
            { key: "created_at", label: "Date", width: 150, value: (h) => new Date(h.created_at || 0).getTime(), render: (h) => <strong>{dateTime(h.created_at)}</strong> },
            {
              key: "open",
              label: "",
              sort: false,
              render: (h) => (
                <button type="button" className="btn btn-sm btn-outline-primary" disabled={busy || h.id === currentId} onClick={() => onOpen(h.id)}>
                  {h.id === currentId ? "Viewing" : "Open"}
                </button>
              ),
            },
            { key: "score", label: "Score", render: (h) => `${h.score}/100` },
            { key: "module_score", label: "Modules" },
            { key: "total_pages_crawled", label: "Pages" },
            { key: "seo_errors", label: "Issues" },
            { key: "critical_issues", label: "Critical + high" },
            { key: "missing_meta_descriptions", label: "Missing meta" },
            { key: "broken_links", label: "Broken links" },
            { key: "median_ttfb_ms", label: "Server reply", render: (h) => ms(h.median_ttfb_ms) },
          ]}
        />
      </Card>
    </>
  );
}

export function DataFilesSection({ report, pages, history }) {
  const sets = useMemo(() => buildDatasets(report, pages, history), [report, pages, history]);
  return (
    <>
      <Card
        icon={Download}
        title="Download your data"
        note="CSV files of this audit. They hold all the data, whatever filters are on. They open in Insights Studio, Google Sheets and Excel."
      >
        <div className="rpt-files">
          {sets.map((s) => (
            <div key={s.id} className="rpt-file">
              <div>
                <strong>{s.name}</strong>
                <p>{s.about}</p>
                <small>
                  {s.rows.length} row{s.rows.length === 1 ? "" : "s"}
                </small>
              </div>
              <button
                type="button"
                className="btn btn-sm btn-outline-primary"
                disabled={!s.rows.length}
                aria-label={`Download ${s.name} CSV`}
                onClick={() => downloadCsv(s, report.website_url)}
              >
                <Download size={13} aria-hidden="true" /> CSV
              </button>
            </div>
          ))}
        </div>
      </Card>
      <Card icon={Globe} title="Use it in Insights Studio">
        <ol className="rpt-steps">
          <li>
            Open <Link to="/insights?tab=sources">Insights Studio</Link> and add the data source <strong>SEO Pilot data</strong>. It reads your audits directly, so it is always up to date.
          </li>
          <li>Create a dashboard, or start from a ready-made one, and add your charts.</li>
          <li>You can also upload the CSV files above, or join the audits with your other data.</li>
        </ol>
      </Card>
    </>
  );
}
