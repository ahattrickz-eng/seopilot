import { useEffect, useMemo, useState } from "react";
import { Download, FileBarChart, Play } from "lucide-react";
import Loading from "../Loading";
import {
  downloadAdminReportCsv,
  getAdminReportCatalog,
  runAdminReport,
} from "../../services/adminService";
import { PLAN_LABELS, PLAN_ORDER } from "../../utils/planColors";

const RANGES = [
  { days: 7, label: "Last 7 days" },
  { days: 30, label: "Last 30 days" },
  { days: 90, label: "Last 90 days" },
  { days: 365, label: "Last 12 months" },
  { days: 3650, label: "All time" },
];

/** Super admin: every report in one place, preview on screen, download as CSV (opens in Excel). */
export default function ReportsTab() {
  const [catalog, setCatalog] = useState([]);
  const [selected, setSelected] = useState("customers");
  const [days, setDays] = useState(30);
  const [custom, setCustom] = useState({ from: "", to: "" });
  const [plan, setPlan] = useState("all");
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    getAdminReportCatalog().then((d) => setCatalog(d.reports || [])).catch((e) => setError(e.message));
  }, []);

  const grouped = useMemo(() => {
    const g = {};
    catalog.forEach((r) => { (g[r.category] = g[r.category] || []).push(r); });
    return g;
  }, [catalog]);

  const spec = catalog.find((r) => r.key === selected);
  const params = () => ({
    plan,
    ...(custom.from && custom.to ? { date_from: custom.from, date_to: custom.to } : { days }),
  });

  const run = async () => {
    setLoading(true); setError("");
    try { setResult(await runAdminReport(selected, { ...params(), limit: 500 })); }
    catch (e) { setError(e.message); setResult(null); }
    finally { setLoading(false); }
  };

  const download = async () => {
    setDownloading(true); setError("");
    try { await downloadAdminReportCsv(selected, params()); }
    catch (e) { setError(e.message); }
    finally { setDownloading(false); }
  };

  // Run automatically when the report or its filters change
  useEffect(() => { if (catalog.length) run(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [selected, days, custom.from, custom.to, plan, catalog.length]);

  return (
    <div className="row g-3">
      <div className="col-12 col-lg-3">
        <section className="content-panel">
          <div className="panel-heading"><div><h5><FileBarChart size={18} className="me-2" />Reports</h5><p>{catalog.length} reports</p></div></div>
          {Object.entries(grouped).map(([cat, items]) => (
            <div key={cat} className="mb-3">
              <div className="text-uppercase small fw-semibold text-muted mb-1" style={{ letterSpacing: ".04em", fontSize: 11 }}>{cat}</div>
              <div className="list-group list-group-flush">
                {items.map((r) => (
                  <button key={r.key} type="button" onClick={() => setSelected(r.key)}
                    className={`list-group-item list-group-item-action px-2 py-1 small rounded ${selected === r.key ? "active" : ""}`}>
                    {r.title}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </section>
      </div>

      <div className="col-12 col-lg-9">
        <section className="content-panel">
          <div className="panel-heading flex-wrap gap-2">
            <div>
              <h5>{spec?.title || "Report"}</h5>
              <p>{spec?.description}</p>
            </div>
          </div>

          <div className="d-flex flex-wrap align-items-center gap-2 mb-3">
            {spec?.uses_dates !== false && (
              <>
                <select className="form-select form-select-sm" style={{ width: "auto" }} aria-label="Date range"
                  value={custom.from ? "" : days} onChange={(e) => { setCustom({ from: "", to: "" }); setDays(Number(e.target.value)); }}>
                  {custom.from && <option value="">Custom range</option>}
                  {RANGES.map((r) => <option key={r.days} value={r.days}>{r.label}</option>)}
                </select>
                <input type="date" className="form-control form-control-sm" style={{ width: 150 }} aria-label="From date"
                  value={custom.from} onChange={(e) => setCustom((c) => ({ ...c, from: e.target.value }))} />
                <input type="date" className="form-control form-control-sm" style={{ width: 150 }} aria-label="To date"
                  value={custom.to} onChange={(e) => setCustom((c) => ({ ...c, to: e.target.value }))} />
              </>
            )}
            <select className="form-select form-select-sm" style={{ width: "auto" }} value={plan} onChange={(e) => setPlan(e.target.value)} aria-label="Plan">
              <option value="all">All plans</option>
              {PLAN_ORDER.map((p) => <option key={p} value={p}>{PLAN_LABELS[p]}</option>)}
            </select>
            <div className="ms-auto d-flex gap-2">
              <button type="button" className="btn btn-sm btn-outline-secondary" onClick={run} disabled={loading}>
                <Play size={14} className="me-1" />Refresh
              </button>
              <button type="button" className="btn btn-sm btn-primary" onClick={download} disabled={downloading || !result}>
                <Download size={14} className="me-1" />{downloading ? "Preparing…" : "Download CSV (Excel)"}
              </button>
            </div>
          </div>

          {error && <div className="alert alert-danger">{error}</div>}
          {loading && <Loading label="Running report..." />}

          {!loading && result && (
            <>
              <div className="small text-muted mb-2">
                {result.total_rows.toLocaleString()} row(s)
                {result.report.uses_dates ? ` · ${result.range.from} → ${result.range.to}` : ""}
                {result.total_rows > result.rows.length ? ` · showing first ${result.rows.length}; the CSV has all rows` : ""}
              </div>
              {result.rows.length === 0 ? (
                <div className="text-center text-muted py-4">No data for these filters.</div>
              ) : (
                <div className="table-responsive" style={{ maxHeight: 560 }}>
                  <table className="table table-sm table-hover align-middle mb-0" style={{ fontSize: 13 }}>
                    <thead className="sticky-top bg-white">
                      <tr>{result.columns.map((c) => <th key={c} className="text-nowrap">{c}</th>)}</tr>
                    </thead>
                    <tbody>
                      {result.rows.map((row, i) => (
                        <tr key={i}>
                          {row.map((v, j) => (
                            <td key={j} className={typeof v === "number" ? "text-end" : ""} style={{ maxWidth: 320, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={String(v)}>
                              {typeof v === "number" ? v.toLocaleString() : String(v)}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
