import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Building2, ChevronDown, ChevronRight, ExternalLink, Globe, Users } from "lucide-react";
import Loading from "../Loading";
import { getAdminCompanies } from "../../services/adminService";

const PLAN_BADGE = {
  basic: "text-bg-secondary",
  professional: "text-bg-primary",
  business: "text-bg-success",
};

const fmtDate = (v) => (v ? new Date(v).toLocaleDateString() : "—");

function scoreClass(score) {
  if (typeof score !== "number") return "text-muted";
  if (score >= 75) return "text-success";
  if (score >= 50) return "text-warning";
  return "text-danger";
}

/** Super admin: every company -> its members (any plan) -> its websites, each opening full details. */
export default function CompaniesTab() {
  const [data, setData] = useState(null);
  const [search, setSearch] = useState("");
  const [plan, setPlan] = useState("all");
  const [open, setOpen] = useState({});
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    const t = setTimeout(() => {
      getAdminCompanies({ search: search || undefined, plan: plan !== "all" ? plan : undefined })
        .then((d) => { if (alive) { setData(d); setError(""); } })
        .catch((e) => alive && setError(e.message));
    }, 250); // debounce typing
    return () => { alive = false; clearTimeout(t); };
  }, [search, plan]);

  const toggle = (key) => setOpen((o) => ({ ...o, [key]: !o[key] }));

  return (
    <section className="content-panel">
      <div className="panel-heading flex-wrap gap-2">
        <div>
          <h5>Companies ({data?.total ?? 0})</h5>
          <p>Every company, its people and all their websites — across all plans. Click a website for full details.</p>
        </div>
        <div className="d-flex flex-wrap gap-2">
          <input className="form-control form-control-sm" style={{ width: 240 }}
            placeholder="Search company, person, email or URL..." value={search}
            onChange={(e) => setSearch(e.target.value)} />
          <select className="form-select form-select-sm" style={{ width: "auto" }} value={plan}
            onChange={(e) => setPlan(e.target.value)} aria-label="Filter by plan">
            <option value="all">All Plans</option>
            <option value="basic">Basic</option>
            <option value="professional">Professional</option>
            <option value="business">Business</option>
          </select>
        </div>
      </div>

      {error && <div className="alert alert-danger">{error}</div>}
      {!data && !error && <Loading label="Loading companies..." />}
      {data && data.companies.length === 0 && (
        <div className="text-center text-muted py-4">No companies match these filters.</div>
      )}

      <div className="d-grid gap-2">
        {data?.companies.map((c) => {
          const key = c.company;
          const isOpen = !!open[key];
          return (
            <div key={key} className="border rounded-3" style={{ borderColor: "#edf0f5" }}>
              <button type="button" onClick={() => toggle(key)}
                className="w-100 d-flex align-items-center gap-3 p-3 bg-transparent border-0 text-start">
                {isOpen ? <ChevronDown size={18} /> : <ChevronRight size={18} />}
                <span className="d-grid place-items-center rounded-3"
                  style={{ width: 38, height: 38, display: "grid", placeItems: "center", background: c.has_company ? "#eeeeff" : "#f1f3f7", color: c.has_company ? "#5856e8" : "#98a2b3" }}>
                  <Building2 size={18} />
                </span>
                <div className="flex-grow-1" style={{ minWidth: 0 }}>
                  <div className={`fw-bold ${c.has_company ? "text-dark" : "text-muted"}`}>{c.company}</div>
                  <small className="text-muted">
                    {Object.entries(c.plans).map(([p, n]) => (
                      <span key={p} className={`badge ${PLAN_BADGE[p] || "text-bg-light"} me-1 text-capitalize`}>{p} · {n}</span>
                    ))}
                  </small>
                </div>
                <div className="d-flex gap-4 text-center flex-shrink-0">
                  <div><div className="fw-bold">{c.total_members}</div><small className="text-muted"><Users size={11} /> People</small></div>
                  <div><div className="fw-bold">{c.total_websites}</div><small className="text-muted"><Globe size={11} /> Websites</small></div>
                  <div><div className="fw-bold">{c.total_reports}</div><small className="text-muted">Reports</small></div>
                  <div><div className={`fw-bold ${scoreClass(c.avg_score)}`}>{c.avg_score ?? "—"}</div><small className="text-muted">Avg score</small></div>
                </div>
              </button>

              {isOpen && (
                <div className="px-3 pb-3">
                  <div className="row g-3">
                    <div className="col-lg-5">
                      <h6 className="small fw-bold text-uppercase text-muted mb-2">People</h6>
                      <table className="table table-sm align-middle issue-table mb-0">
                        <thead><tr><th>Name</th><th>Plan</th><th>Registered</th></tr></thead>
                        <tbody>
                          {c.members.map((m) => (
                            <tr key={m.id}>
                              <td>
                                <Link to={`/admin/users/${m.id}`} className="fw-semibold">{m.name}</Link>
                                {m.role === "super_admin" && <span className="badge text-bg-dark ms-1">ADMIN</span>}
                                {m.status === "suspended" && <span className="badge text-bg-danger ms-1">suspended</span>}
                                <br /><small className="text-muted">{m.email}</small>
                              </td>
                              <td><span className={`badge ${PLAN_BADGE[m.plan] || "text-bg-light"} text-capitalize`}>{m.plan}</span></td>
                              <td>{fmtDate(m.registered)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <div className="col-lg-7">
                      <h6 className="small fw-bold text-uppercase text-muted mb-2">Websites</h6>
                      {c.websites.length === 0 ? (
                        <div className="text-muted small py-2">No websites added yet.</div>
                      ) : (
                        <table className="table table-sm align-middle issue-table mb-0">
                          <thead><tr><th>Website</th><th>Owner</th><th>Score</th><th>Reports</th><th>Last audit</th></tr></thead>
                          <tbody>
                            {c.websites.map((w) => (
                              <tr key={w.id}>
                                <td>
                                  <Link to={`/admin/websites/${w.id}`} className="fw-semibold">{w.name || w.url}</Link>
                                  <br />
                                  <a href={w.url} target="_blank" rel="noreferrer" className="text-muted small">
                                    {w.url} <ExternalLink size={10} />
                                  </a>
                                </td>
                                <td>{w.owner_name}<br /><span className={`badge ${PLAN_BADGE[w.owner_plan] || "text-bg-light"} text-capitalize`}>{w.owner_plan}</span></td>
                                <td className={`fw-bold ${scoreClass(w.latest_score)}`}>{w.latest_score ?? "—"}</td>
                                <td>{w.total_reports}</td>
                                <td>{fmtDate(w.last_audit_at)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      )}
                    </div>
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}
