import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Download, Eye, FolderOpen, Trash2 } from "lucide-react";
import {
  adminDeleteReportFiles,
  downloadAdminReportFile,
  getAdminReportFiles,
  viewAdminReportFile,
} from "../../services/adminService";
import { findModule, scoreTone } from "../../utils/optimizationModules";

const fmtDate = (v) => (v ? new Date(v).toLocaleString() : "—");
const fmtSize = (b) => (b >= 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round((b || 0) / 1024))} KB`);

/** History of audits saved in the report folder: one website's (websiteId) or everyone's. */
export default function SavedReports({ websiteId = "", refreshToken = null }) {
  const [data, setData] = useState(null);
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [confirmId, setConfirmId] = useState("");

  const load = useCallback(
    () => getAdminReportFiles({ website_id: websiteId || undefined, search: search.trim() || undefined }),
    [websiteId, search]
  );

  useEffect(() => {
    let active = true;
    const t = setTimeout(() => {
      load()
        .then((d) => active && setData(d))
        .catch((e) => active && setError(e.message));
    }, 250);
    return () => {
      active = false;
      clearTimeout(t);
    };
  }, [load, refreshToken]);

  const run = async (key, action) => {
    setBusy(key);
    setError("");
    try {
      await action();
    } catch (e) {
      setError(e.message || "Could not open this report.");
    } finally {
      setBusy("");
    }
  };

  const remove = (id) =>
    run(id, async () => {
      await adminDeleteReportFiles(id);
      setConfirmId("");
      setData(await load());
    });

  const rows = data?.reports || [];
  const cols = websiteId ? 7 : 9;

  return (
    <div>
      <div className="d-flex flex-wrap justify-content-between align-items-start gap-2 mb-3">
        <small className="text-muted" style={{ overflowWrap: "anywhere" }}>
          <FolderOpen size={14} className="me-1" />
          {data ? `${data.total} saved report(s), ${fmtSize(data.total_size_bytes)}. Folder: ${data.root}` : "Loading saved reports..."}
        </small>
        {!websiteId && (
          <input
            className="form-control form-control-sm"
            style={{ width: 240 }}
            placeholder="Search URL or owner..."
            aria-label="Search saved reports"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        )}
      </div>

      {error && <div className="alert alert-danger py-2">{error}</div>}

      <div className="table-responsive">
        <table className="table align-middle issue-table mb-0">
          <thead>
            <tr>
              <th>Audit date</th>
              {!websiteId && <th>Website</th>}
              {!websiteId && <th>Owner</th>}
              <th>SEO score</th>
              <th>Module score</th>
              <th>Modules</th>
              <th>Pages</th>
              <th>Issues</th>
              <th>Report files</th>
            </tr>
          </thead>
          <tbody>
            {data && rows.length === 0 && (
              <tr>
                <td colSpan={cols} className="text-center text-muted py-4">
                  {search.trim() ? "No saved reports match this search." : "No saved reports yet. Each finished audit is saved here."}
                </td>
              </tr>
            )}
            {rows.map((r) => (
              <tr key={r.report_id}>
                <td style={{ whiteSpace: "nowrap" }}>{fmtDate(r.created_at)}</td>
                {!websiteId && (
                  <td className="fw-semibold">
                    {r.website_deleted ? (
                      <>
                        {r.website_url} <span className="badge text-bg-secondary">Deleted by customer</span>
                      </>
                    ) : (
                      <Link to={`/admin/websites/${r.website_id}`}>{r.website_url}</Link>
                    )}
                  </td>
                )}
                {!websiteId && <td><small>{r.owner_email || "—"}</small></td>}
                <td className="fw-bold" style={{ color: scoreTone(r.score) }}>{r.score ?? "—"}</td>
                <td className="fw-bold" style={{ color: scoreTone(r.module_score) }}>{r.module_score ?? "—"}</td>
                <td><small>{(r.modules || []).map((m) => findModule(m)?.short || m).join(", ") || "—"}</small></td>
                <td>{r.pages_scanned}</td>
                <td>{r.total_issues}</td>
                <td>
                  <div className="d-flex flex-wrap gap-1">
                    <button type="button" className="btn btn-sm btn-primary" disabled={busy === r.report_id}
                      onClick={() => run(r.report_id, () => viewAdminReportFile(r.report_id))}>
                      <Eye size={14} /> View
                    </button>
                    {["html", "csv", "json"].map((kind) => (
                      <button key={kind} type="button" className="btn btn-sm btn-outline-secondary" disabled={busy === r.report_id}
                        aria-label={`Download ${kind.toUpperCase()}`}
                        onClick={() => run(r.report_id, () => downloadAdminReportFile(r.report_id, kind))}>
                        <Download size={13} /> {kind.toUpperCase()}
                      </button>
                    ))}
                    {r.website_deleted && (confirmId === r.report_id ? (
                      <>
                        <button type="button" className="btn btn-sm btn-danger" disabled={busy === r.report_id}
                          onClick={() => remove(r.report_id)}>Delete permanently</button>
                        <button type="button" className="btn btn-sm btn-outline-secondary" onClick={() => setConfirmId("")}>Cancel</button>
                      </>
                    ) : (
                      <button type="button" className="btn btn-sm btn-outline-danger" aria-label="Delete saved report"
                        onClick={() => setConfirmId(r.report_id)}><Trash2 size={13} /></button>
                    ))}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data && data.total > rows.length && (
        <small className="text-muted d-block mt-2">Showing the newest {rows.length} of {data.total} reports.</small>
      )}
    </div>
  );
}
