import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Eye, Link2, Link2Off } from "lucide-react";

import StatCard from "../StatCard";
import { adminStopShare, getAdminShares } from "../../services/adminService";

const fmtDate = (v) => (v ? new Date(v).toLocaleString() : "—");

/** Super admin: every report link customers have shared, with a switch-off button. */
export default function ShareLinksTab() {
  const [data, setData] = useState(null);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("all");
  const [confirmId, setConfirmId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(() => getAdminShares({ search: search.trim() || undefined, status }), [search, status]);

  useEffect(() => {
    let active = true;
    const t = setTimeout(() => {
      load()
        .then((d) => {
          if (!active) return;
          setData(d);
          setError("");
        })
        .catch((e) => active && setError(e.message));
    }, 250);
    return () => {
      active = false;
      clearTimeout(t);
    };
  }, [load]);

  const stop = async (reportId) => {
    setBusy(true);
    setError("");
    try {
      await adminStopShare(reportId);
      setConfirmId("");
      setData(await load());
    } catch (e) {
      setError(e.message || "Could not turn off this link.");
    } finally {
      setBusy(false);
    }
  };

  const rows = data?.shares || [];
  const filtered = Boolean(search.trim()) || status !== "all";

  return (
    <div>
      <div className="stats-grid mb-3">
        <StatCard label="Links made" value={data?.summary.total ?? "—"} icon={Link2} />
        <StatCard label="Open now" value={data?.summary.active ?? "—"} icon={Link2} tone="green" />
        <StatCard label="Times opened" value={data?.summary.views ?? "—"} icon={Eye} tone="purple" />
      </div>

      <section className="content-panel">
        <div className="panel-heading flex-wrap gap-2">
          <div>
            <h5>Shared report links</h5>
            <p>Anyone with an open link can read that report without signing in.</p>
          </div>
          <div className="d-flex flex-wrap gap-2">
            <input className="form-control form-control-sm" style={{ width: 220 }} placeholder="Search website or owner..."
              aria-label="Search share links" value={search} onChange={(e) => setSearch(e.target.value)} />
            <select className="form-select form-select-sm" style={{ width: "auto" }} aria-label="Filter by status"
              value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="all">All links</option>
              <option value="active">Open</option>
              <option value="expired">Expired</option>
            </select>
          </div>
        </div>

        {error && <div className="alert alert-danger py-2">{error}</div>}

        <div className="table-responsive">
          <table className="table align-middle issue-table mb-0">
            <thead>
              <tr>
                <th>Website</th><th>Owner</th><th>Status</th><th>Created</th><th>Ends</th><th>Opened</th><th>Last opened</th><th>Action</th>
              </tr>
            </thead>
            <tbody>
              {!data && !error && <tr><td colSpan="8" className="text-center text-muted py-4">Loading share links...</td></tr>}
              {data && rows.length === 0 && (
                <tr>
                  <td colSpan="8" className="text-center text-muted py-4">
                    {filtered ? "No links match this search." : "No customer has shared a report yet."}
                  </td>
                </tr>
              )}
              {rows.map((r) => (
                <tr key={r.report_id}>
                  <td className="fw-semibold"><Link to={`/admin/websites/${r.website_id}`}>{r.website_url || "Website"}</Link></td>
                  <td>
                    <Link to={`/admin/users/${r.owner_id}`}>{r.owner_name || "—"}</Link>
                    <br />
                    <small className="text-muted">{r.owner_email}</small>
                  </td>
                  <td>
                    <span className={`badge rounded-pill ${r.status === "active" ? "text-bg-success" : "text-bg-secondary"}`}>
                      {r.status === "active" ? "Open" : "Expired"}
                    </span>
                  </td>
                  <td>{fmtDate(r.created_at)}</td>
                  <td>{r.expires_at ? fmtDate(r.expires_at) : "No end date"}</td>
                  <td>{r.views}</td>
                  <td>{fmtDate(r.last_viewed_at)}</td>
                  <td>
                    {confirmId === r.report_id ? (
                      <div className="d-flex gap-1">
                        <button type="button" className="btn btn-sm btn-danger text-nowrap" disabled={busy} onClick={() => stop(r.report_id)}>Yes, turn off</button>
                        <button type="button" className="btn btn-sm btn-outline-secondary" disabled={busy} onClick={() => setConfirmId("")}>Cancel</button>
                      </div>
                    ) : (
                      <button type="button" className="btn btn-sm btn-outline-danger text-nowrap" onClick={() => setConfirmId(r.report_id)}>
                        <Link2Off size={14} /> Turn off
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {data && data.total > rows.length && (
          <small className="text-muted d-block mt-2">Showing the newest {rows.length} of {data.total} links.</small>
        )}
      </section>
    </div>
  );
}