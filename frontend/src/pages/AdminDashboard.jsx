import { useCallback, useEffect, useState } from "react";
import { Link, Navigate, useParams } from "react-router-dom";
import {
  Activity,
  Building2,
  BarChart3,
  Coins,
  CalendarClock,
  FileBarChart,
  FileText,
  Gift,
  Globe,
  KeyRound,
  LineChart,
  UserCog,
  Plug,
  RefreshCw,
  ScrollText,
  Search,
  Shield,
  Sparkles,
  UserPlus,
  Users,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import {
  adminCreateUser,
  getAdminAiUsage,
  getAdminCredits,
  getAdminDashboard,
  getAdminLogs,
  getAdminUsers,
  getAdminWebsites,
  getAdminWordPress,
} from "../services/adminService";
import Loading from "../components/Loading";
import CompaniesTab from "../components/admin/CompaniesTab";
import RegistrationsPanel from "../components/admin/RegistrationsPanel";
import SettingsTab from "../components/admin/SettingsTab";
import AnalyticsTab from "../components/admin/AnalyticsTab";
import ReportsTab from "../components/admin/ReportsTab";
import SubscriptionsTab from "../components/admin/SubscriptionsTab";
import PaymentsTab from "../components/admin/PaymentsTab";
import CreditAllotmentTab from "../components/admin/CreditAllotmentTab";
import AccountSecurityTab from "../components/admin/AccountSecurityTab";
import ModulesAdminTab from "../components/admin/ModulesAdminTab";
import ShareLinksTab from "../components/admin/ShareLinksTab";
import SavedReports from "../components/admin/SavedReports";
import { PLAN_COLORS } from "../utils/planColors";
import { findAdminSection } from "../components/admin/adminMenu";
import { scoreTone } from "../utils/optimizationModules";
import StatCard from "../components/StatCard";

export default function AdminDashboard() {
  const { section } = useParams();
  const current = findAdminSection(section);
  const activeTab = current?.id;
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [overviewData, setOverviewData] = useState(null);
  const [usersData, setUsersData] = useState({ users: [], total: 0 });
  const [websitesData, setWebsitesData] = useState({ websites: [], total: 0 });
  const [creditsData, setCreditsData] = useState(null);
  const [aiUsageData, setAiUsageData] = useState(null);
  const [wpData, setWpData] = useState(null);
  const [logsData, setLogsData] = useState({ logs: [], total: 0 });

  // Filters
  const [userSearch, setUserSearch] = useState("");
  const [userPlanFilter, setUserPlanFilter] = useState("all");
  const [userStatusFilter, setUserStatusFilter] = useState("all");
  const [siteSearch, setSiteSearch] = useState("");
  const [siteStatusFilter, setSiteStatusFilter] = useState("all");
  const [logEventFilter, setLogEventFilter] = useState("all");
  const [logSearch, setLogSearch] = useState("");

  // Create user form
  const [showCreate, setShowCreate] = useState(false);
  const [creating, setCreating] = useState(false);
  const [createMsg, setCreateMsg] = useState("");
  const [newUser, setNewUser] = useState({ name: "", email: "", password: "", plan: "basic", company: "" });

  const [refreshKey, setRefreshKey] = useState(0);

  const loadAll = useCallback(async (opts) => {
    const silent = opts?.silent === true; // auto-refresh: update data without resetting sub-tabs
    if (!silent) {
      setError("");
      setRefreshKey((k) => k + 1);
    }
    try {
      const [ov, us, ws, cr, ai, wp, lg] = await Promise.all([
        getAdminDashboard(),
        getAdminUsers({
          search: userSearch || undefined,
          plan: userPlanFilter !== "all" ? userPlanFilter : undefined,
          status: userStatusFilter !== "all" ? userStatusFilter : undefined,
        }),
        getAdminWebsites({
          search: siteSearch || undefined,
          crawl_status: siteStatusFilter !== "all" ? siteStatusFilter : undefined,
        }),
        getAdminCredits(),
        getAdminAiUsage(),
        getAdminWordPress(),
        getAdminLogs({
          event_type: logEventFilter !== "all" ? logEventFilter : undefined,
          search: logSearch || undefined,
        }),
      ]);
      setOverviewData(ov);
      setUsersData(us);
      setWebsitesData(ws);
      setCreditsData(cr);
      setAiUsageData(ai);
      setWpData(wp);
      setLogsData(lg);
      setLastUpdated(new Date());
    } catch (err) {
      setError(err.message || "Failed to load admin data.");
    } finally {
      setLoading(false);
    }
  }, [
    userSearch,
    userPlanFilter,
    userStatusFilter,
    siteSearch,
    siteStatusFilter,
    logEventFilter,
    logSearch,
  ]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  // Live auto-refresh so new registrations, audits and module checks appear without reloading
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [lastUpdated, setLastUpdated] = useState(null);
  const LIVE_TABS = ["overview", "customers", "websites", "credits", "wordpress", "logs"];
  const liveTab = LIVE_TABS.includes(activeTab);
  useEffect(() => {
    if (!autoRefresh || !liveTab) return undefined;
    const t = setInterval(() => loadAll({ silent: true }), 30000);
    return () => clearInterval(t);
  }, [autoRefresh, liveTab, loadAll]);

  const submitCreateUser = async (e) => {
    e.preventDefault();
    setCreating(true);
    setCreateMsg("");
    try {
      await adminCreateUser(newUser);
      setCreateMsg(`User ${newUser.email} created.`);
      setNewUser({ name: "", email: "", password: "", plan: "basic", company: "" });
      setShowCreate(false);
      await loadAll();
    } catch (err) {
      setCreateMsg(err.message);
    } finally {
      setCreating(false);
    }
  };

  if (!current) {
    return <Navigate to="/admin/overview" replace />;
  }

  if (loading) {
    return <Loading label="Loading Super Admin Dashboard..." />;
  }

  const ov = overviewData?.overview || {};
  const mods = overviewData?.modules || {};
  const planBreakdown = overviewData?.plan_breakdown || {};
  const planChartData = Object.entries(planBreakdown).map(([k, v]) => ({
    name: k.charAt(0).toUpperCase() + k.slice(1),
    value: v,
    color: PLAN_COLORS[k] || "#5856e8",
  }));

  const crawlChartData = [
    { name: "Successful Crawls", count: ov.successful_crawls ?? 0 },
    { name: "Failed Crawls", count: ov.failed_crawls ?? 0 },
    { name: "AI Requests", count: ov.total_ai_requests ?? 0 },
    { name: "WP Connected", count: ov.total_connected_wordpress_websites ?? 0 },
  ];

  return (
    <div className="fade-in">
      <div className="page-heading">
        <div>
          <span className="eyebrow">
            <Shield size={12} className="me-1" />
            SUPER ADMIN CONSOLE
          </span>
          <h2>{current.title}</h2>
        </div>
        <div className="d-flex align-items-center gap-3 flex-wrap">
          {liveTab && (
            <div className="form-check form-switch m-0">
              <input className="form-check-input" type="checkbox" role="switch" id="admin-auto-refresh"
                checked={autoRefresh} onChange={(e) => setAutoRefresh(e.target.checked)} />
              <label className="form-check-label small" htmlFor="admin-auto-refresh">
                Auto-refresh (30 s){lastUpdated ? ` · updated ${lastUpdated.toLocaleTimeString()}` : ""}
              </label>
            </div>
          )}
          <button type="button" className="btn btn-sm btn-primary" onClick={() => loadAll()}>
            <RefreshCw size={14} /> Refresh Live Data
          </button>
        </div>
      </div>

      {error && <div className="alert alert-danger">{error}</div>}

      {activeTab === "analytics" && <AnalyticsTab key={refreshKey} />}
      {activeTab === "reports" && <ReportsTab key={refreshKey} />}
      {activeTab === "subscriptions" && <SubscriptionsTab key={refreshKey} />}
      {activeTab === "payments" && <PaymentsTab key={refreshKey} />}
      {activeTab === "allotment" && <CreditAllotmentTab key={refreshKey} />}
      {activeTab === "account" && <AccountSecurityTab />}
      {activeTab === "modules" && <ModulesAdminTab key={refreshKey} />}

      {/* TAB 1: OVERVIEW ANALYTICS */}
      {activeTab === "overview" && (
        <div>
          <RegistrationsPanel refreshKey={refreshKey} />
          <div className="stats-grid mb-3">
            <StatCard
              label="Total Registered Users"
              value={ov.total_registered_users ?? 0}
              note={`Active users (30d): ${ov.active_users ?? 0}`}
              icon={Users}
            />
            <StatCard
              label="Websites Registered"
              value={ov.total_websites_registered ?? 0}
              note={`Total SEO reports: ${ov.total_seo_reports ?? 0}`}
              icon={Globe}
              tone="purple"
            />
            <StatCard
              label="Total Credits Used"
              value={ov.total_credits_used ?? 0}
              note={`Remaining platform credits: ${ov.total_remaining_credits ?? 0}`}
              icon={Coins}
              tone="orange"
            />
            <StatCard
              label="Total AI Requests"
              value={ov.total_ai_requests ?? 0}
              note="Completed Gemini/AI operations"
              icon={Sparkles}
              tone="green"
            />
          </div>

          <div className="stats-grid mb-4">
            <StatCard
              label="WP Plugin Installations"
              value={ov.total_wordpress_plugin_installations ?? 0}
              note="Measurable unique WordPress sites"
              icon={Plug}
            />
            <StatCard
              label="Connected WP Websites"
              value={ov.total_connected_wordpress_websites ?? 0}
              note="Active premium API key links"
              icon={Activity}
              tone="green"
            />
            <StatCard
              label="Successful Crawls"
              value={ov.successful_crawls ?? 0}
              note="Completed background crawl jobs"
              icon={FileText}
              tone="purple"
            />
            <StatCard
              label="Failed Crawls"
              value={ov.failed_crawls ?? 0}
              note="Jobs requiring inspection"
              icon={Search}
              tone="orange"
            />
          </div>

          <div className="row g-3">
            <div className="col-md-5">
              <section className="content-panel h-100">
                <h5>Subscription Plan Distribution</h5>
                <div style={{ width: "100%", height: 240 }}>
                  <ResponsiveContainer>
                    <PieChart>
                      <Pie
                        data={planChartData}
                        dataKey="value"
                        nameKey="name"
                        outerRadius={80}
                        label
                      >
                        {planChartData.map((entry) => (
                          <Cell key={entry.name} fill={entry.color} />
                        ))}
                      </Pie>
                      <Tooltip />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
              </section>
            </div>
            <div className="col-md-7">
              <section className="content-panel h-100">
                <h5>Operational Volume (Live)</h5>
                <div style={{ width: "100%", height: 240 }}>
                  <ResponsiveContainer>
                    <BarChart data={crawlChartData}>
                      <CartesianGrid strokeDasharray="3 3" />
                      <XAxis dataKey="name" fontSize={12} />
                      <YAxis allowDecimals={false} />
                      <Tooltip />
                      <Bar dataKey="count" fill="#5856e8" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </section>
            </div>
          </div>

          {/* Optimization modules across all customers (latest audit per website) */}
          <section className="content-panel mt-3">
            <div className="panel-heading flex-wrap gap-2">
              <div>
                <h5>SEO &amp; GEO modules: customer scores</h5>
                <p>
                  {mods.module_audits ?? 0} module audit(s) · {mods.websites_with_modules ?? 0} website(s) checked
                  {mods.avg_overall_score != null ? ` · average overall ${mods.avg_overall_score}/100` : ""}. Latest audit per website.
                </p>
              </div>
              <Link to="/admin/modules" className="text-link">Module settings &amp; details →</Link>
            </div>
            {(mods.per_module || []).some((m) => m.websites > 0) ? (
              <div className="cat-scores-grid">
                {(mods.per_module || []).map((m) => (
                  <div className="cat-score-box" key={m.id}>
                    <div className="d-flex justify-content-between align-items-baseline mb-2">
                      <span>{m.short} <small className="text-muted">({m.websites} site{m.websites === 1 ? "" : "s"})</small></span>
                      <strong style={{ color: scoreTone(m.avg_score) }}>{m.avg_score != null ? `${m.avg_score}/100` : "—"}</strong>
                    </div>
                    <div className="progress" style={{ height: 7 }}>
                      <div className="progress-bar" style={{ width: `${m.avg_score ?? 0}%`, backgroundColor: scoreTone(m.avg_score) }} />
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="empty-state py-3">No customer has run a module audit yet.</div>
            )}
          </section>
        </div>
      )}

      {/* COMPANIES */}
      {activeTab === "companies" && <CompaniesTab key={refreshKey} />}
      {activeTab === "shares" && <ShareLinksTab key={refreshKey} />}
      {activeTab === "settings" && <SettingsTab key={refreshKey} />}

      {/* TAB 2: USER MANAGEMENT */}
      {activeTab === "customers" && (
        <section className="content-panel">
          <div className="panel-heading flex-wrap gap-2">
            <div>
              <h5>User Management ({usersData.total})</h5>
              <p>Search and filter all registered SEOPilot accounts.</p>
            </div>
            <div className="d-flex flex-wrap gap-2">
              <input
                className="form-control form-control-sm"
                style={{ width: 220 }}
                placeholder="Search name, email or company..."
                value={userSearch}
                onChange={(e) => setUserSearch(e.target.value)}
              />
              <select
                className="form-select form-select-sm"
                style={{ width: "auto" }}
                value={userPlanFilter}
                onChange={(e) => setUserPlanFilter(e.target.value)}
              >
                <option value="all">All Plans</option>
                <option value="basic">Basic</option>
                <option value="professional">Professional</option>
                <option value="business">Business</option>
              </select>
              <select
                className="form-select form-select-sm"
                style={{ width: "auto" }}
                value={userStatusFilter}
                onChange={(e) => setUserStatusFilter(e.target.value)}
              >
                <option value="all">All Status</option>
                <option value="active">Active</option>
                <option value="suspended">Suspended</option>
              </select>
              <button
                type="button"
                className="btn btn-sm btn-primary"
                onClick={() => setShowCreate((v) => !v)}
              >
                <UserPlus size={14} /> Create user
              </button>
            </div>
          </div>

          {showCreate && (
            <form className="row g-2 align-items-end mb-3 p-3 border rounded" onSubmit={submitCreateUser}>
              <div className="col-md-3">
                <label className="form-label small fw-semibold">Full name</label>
                <input className="form-control form-control-sm" required minLength={2}
                  value={newUser.name} onChange={(e) => setNewUser({ ...newUser, name: e.target.value })} />
              </div>
              <div className="col-md-3">
                <label className="form-label small fw-semibold">Email</label>
                <input type="email" className="form-control form-control-sm" required
                  value={newUser.email} onChange={(e) => setNewUser({ ...newUser, email: e.target.value })} />
              </div>
              <div className="col-md-2">
                <label className="form-label small fw-semibold">Password</label>
                <input type="text" className="form-control form-control-sm" required minLength={8} maxLength={72}
                  value={newUser.password} onChange={(e) => setNewUser({ ...newUser, password: e.target.value })} />
              </div>
              <div className="col-md-3">
                <label className="form-label small fw-semibold">Company</label>
                <input className="form-control form-control-sm" maxLength={120} placeholder="Optional"
                  value={newUser.company} onChange={(e) => setNewUser({ ...newUser, company: e.target.value })} />
              </div>
              <div className="col-md-2">
                <label className="form-label small fw-semibold">Plan</label>
                <select className="form-select form-select-sm" value={newUser.plan}
                  onChange={(e) => setNewUser({ ...newUser, plan: e.target.value })}>
                  <option value="basic">Basic</option>
                  <option value="professional">Professional</option>
                  <option value="business">Business</option>
                </select>
              </div>
              <div className="col-md-2">
                <button className="btn btn-sm btn-success w-100" disabled={creating}>
                  {creating ? "Creating..." : "Create"}
                </button>
              </div>
              <div className="col-12">
                <small className="text-muted">
                  Password needs 8+ characters, 1 capital, 1 number and 1 symbol. The email is marked verified (no OTP). Share the password privately.
                </small>
              </div>
            </form>
          )}
          {createMsg && <div className="alert alert-info py-2">{createMsg}</div>}

          <div className="table-responsive">
            <table className="table align-middle issue-table mb-0">
              <thead>
                <tr>
                  <th>User Name</th>
                  <th>Company</th>
                  <th>Email</th>
                  <th>Registered</th>
                  <th>Last Login</th>
                  <th>Plan</th>
                  <th>Websites</th>
                  <th>Reports</th>
                  <th>Initial Cr.</th>
                  <th>Used Cr.</th>
                  <th>Remaining</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {(usersData.users || []).map((u) => (
                  <tr key={u.id}>
                    <td className="fw-semibold text-dark">
                      <Link to={`/admin/users/${u.id}`}>{u.name}</Link>{" "}
                      {u.role === "super_admin" && (
                        <span className="badge text-bg-dark ms-1">ADMIN</span>
                      )}
                    </td>
                    <td>{u.company || <span className="text-muted">—</span>}</td>
                    <td>{u.email}</td>
                    <td style={{ whiteSpace: "nowrap" }}>
                      {u.registration_date
                        ? new Date(u.registration_date).toLocaleDateString()
                        : "—"}
                    </td>
                    <td style={{ whiteSpace: "nowrap" }}>
                      {u.last_login ? new Date(u.last_login).toLocaleString() : "—"}
                    </td>
                    <td className="text-capitalize fw-semibold">{u.effective_plan}</td>
                    <td>{u.total_websites}</td>
                    <td>{u.total_reports}</td>
                    <td>{u.initial_credits}</td>
                    <td>{u.used_credits}</td>
                    <td className="fw-bold text-primary">{u.remaining_credits}</td>
                    <td>
                      <span
                        className={`badge rounded-pill ${
                          u.account_status === "active"
                            ? "text-bg-success"
                            : "text-bg-danger"
                        }`}
                      >
                        {u.account_status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* TAB 3: WEBSITE MONITORING */}
      {activeTab === "websites" && (
        <section className="content-panel">
          <div className="panel-heading flex-wrap gap-2">
            <div>
              <h5>Website Monitoring ({websitesData.total})</h5>
              <p>Track crawl health, page coverage, and critical/warning issues per site.</p>
            </div>
            <div className="d-flex flex-wrap gap-2">
              <input
                className="form-control form-control-sm"
                style={{ width: 220 }}
                placeholder="Search URL or owner..."
                value={siteSearch}
                onChange={(e) => setSiteSearch(e.target.value)}
              />
              <select
                className="form-select form-select-sm"
                style={{ width: "auto" }}
                value={siteStatusFilter}
                onChange={(e) => setSiteStatusFilter(e.target.value)}
              >
                <option value="all">All Crawl Statuses</option>
                <option value="completed">Completed</option>
                <option value="running">Running</option>
                <option value="failed">Failed</option>
                <option value="active">Pending</option>
              </select>
            </div>
          </div>

          <div className="table-responsive">
            <table className="table align-middle issue-table mb-0">
              <thead>
                <tr>
                  <th>Website URL</th>
                  <th>Company</th>
                  <th>Owner</th>
                  <th>Plan</th>
                  <th>Registered</th>
                  <th>Built With</th>
                  <th>Crawl Status</th>
                  <th>Pages Found</th>
                  <th>Pages Crawled</th>
                  <th>SEO Issues</th>
                  <th>Critical</th>
                  <th>Warnings</th>
                  <th>SEO Score</th>
                  <th>Modules</th>
                </tr>
              </thead>
              <tbody>
                {(websitesData.websites || []).map((w) => (
                  <tr key={w.id}>
                    <td className="fw-semibold text-dark">
                      <Link to={`/admin/websites/${w.id}`}>{w.website_url}</Link>
                    </td>
                    <td>{w.company || <span className="text-muted">—</span>}</td>
                    <td>
                      {w.website_owner}
                      <br />
                      <small className="text-muted">{w.owner_email}</small>
                    </td>
                    <td className="text-capitalize">{w.subscription_plan}</td>
                    <td style={{ whiteSpace: "nowrap" }}>
                      {w.registration_date
                        ? new Date(w.registration_date).toLocaleDateString()
                        : "—"}
                    </td>
                    <td>{w.platform || <span className="text-muted">—</span>}</td>
                    <td>
                      <span
                        className={`badge rounded-pill ${
                          w.crawl_status === "completed"
                            ? "text-bg-success"
                            : w.crawl_status === "failed"
                            ? "text-bg-danger"
                            : "text-bg-secondary"
                        }`}
                      >
                        {w.crawl_status}
                      </span>
                    </td>
                    <td>{w.pages_found}</td>
                    <td>{w.pages_crawled}</td>
                    <td>{w.seo_issues}</td>
                    <td className="text-danger fw-bold">{w.critical_issues}</td>
                    <td className="text-warning fw-bold">{w.warning_issues}</td>
                    <td className="fw-bold" style={{ color: scoreTone(w.latest_score) }}>{w.latest_score ?? "—"}</td>
                    <td style={{ whiteSpace: "nowrap" }}>
                      <Link to={`/admin/websites/${w.id}/modules`} className="text-decoration-none">
                        {w.modules_audited ? (
                          <>
                            <strong style={{ color: scoreTone(w.module_score) }}>{w.module_score ?? "—"}</strong>
                            <small className="text-muted"> · {w.modules_audited} mod.</small>
                          </>
                        ) : (
                          <small>Audit →</small>
                        )}
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {activeTab === "websites" && (
        <section className="content-panel mt-3">
          <h5 className="mb-1">Audit report history</h5>
          <p className="text-muted small mb-3">Every finished audit is saved to the report folder and stays here even if the customer deletes the website.</p>
          <SavedReports refreshToken={lastUpdated} />
        </section>
      )}

      {/* TAB 4: CREDIT MONITORING */}
      {activeTab === "credits" && (
        <div>
          <div className="stats-grid mb-4">
            <StatCard
              label="Total Credits Issued"
              value={creditsData?.summary?.total_credits_issued ?? 0}
              icon={Coins}
            />
            <StatCard
              label="Total Credits Consumed"
              value={creditsData?.summary?.total_credits_consumed ?? 0}
              icon={Sparkles}
              tone="orange"
            />
            <StatCard
              label="Remaining Credits"
              value={creditsData?.summary?.remaining_credits ?? 0}
              icon={Activity}
              tone="green"
            />
            <StatCard
              label="AI Operations Logged"
              value={aiUsageData?.ai_operation_history?.length ?? 0}
              icon={BarChart3}
              tone="purple"
            />
          </div>

          <section className="content-panel mb-4">
            <h5>User-Wise Credit Usage</h5>
            <div className="table-responsive">
              <table className="table align-middle issue-table mb-0">
                <thead>
                  <tr>
                    <th>User</th>
                    <th>Email</th>
                    <th>Plan</th>
                    <th>Issued</th>
                    <th>Consumed</th>
                    <th>Remaining</th>
                  </tr>
                </thead>
                <tbody>
                  {(creditsData?.user_credit_usage || []).map((u) => (
                    <tr key={u.user_id}>
                      <td className="fw-semibold text-dark">{u.name}</td>
                      <td>{u.email}</td>
                      <td className="text-capitalize">{u.plan}</td>
                      <td>{u.initial_credits}</td>
                      <td>{u.used_credits}</td>
                      <td className="fw-bold text-primary">{u.remaining_credits}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="content-panel">
            <h5>AI Operation &amp; Credit History</h5>
            <div className="table-responsive">
              <table className="table align-middle issue-table mb-0">
                <thead>
                  <tr>
                    <th>Timestamp</th>
                    <th>User</th>
                    <th>Operation</th>
                    <th>Source</th>
                    <th>Before</th>
                    <th>Deducted</th>
                    <th>After</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {(aiUsageData?.ai_operation_history || []).map((tx) => (
                    <tr key={tx.id}>
                      <td style={{ whiteSpace: "nowrap" }}>
                        {tx.created_at ? new Date(tx.created_at).toLocaleString() : "—"}
                      </td>
                      <td>{tx.user_email || tx.user_id}</td>
                      <td className="fw-semibold">{tx.operation_name}</td>
                      <td>{tx.source}</td>
                      <td>{tx.credits_before}</td>
                      <td>{tx.credits_deducted}</td>
                      <td>{tx.credits_after}</td>
                      <td>
                        <span
                          className={`badge rounded-pill ${
                            tx.status === "completed"
                              ? "text-bg-success"
                              : "text-bg-warning"
                          }`}
                        >
                          {tx.status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}

      {/* TAB 5: WORDPRESS MONITORING */}
      {activeTab === "wordpress" && (
        <div>
          <div className="stats-grid mb-3">
            <StatCard
              label="Total Installations"
              value={wpData?.summary?.total_plugin_installations ?? 0}
              note="Measurable WP sites"
              icon={Plug}
            />
            <StatCard
              label="Free Plugin Analyses"
              value={wpData?.summary?.free_plugin_usage ?? 0}
              note={`Reports: ${wpData?.summary?.free_reports_generated ?? 0}`}
              icon={Globe}
              tone="purple"
            />
            <StatCard
              label="Connected Accounts"
              value={wpData?.summary?.connected_accounts ?? 0}
              note={`Pro: ${wpData?.summary?.professional_connections ?? 0} · Biz: ${
                wpData?.summary?.business_connections ?? 0
              }`}
              icon={Users}
              tone="green"
            />
            <StatCard
              label="WP API / AI Requests"
              value={`${wpData?.summary?.api_requests ?? 0} / ${
                wpData?.summary?.ai_requests ?? 0
              }`}
              note="Total API & AI requests"
              icon={Sparkles}
              tone="orange"
            />
          </div>

          <section className="content-panel">
            <h5>WordPress Connections</h5>
            <div className="table-responsive">
              <table className="table align-middle issue-table mb-0">
                <thead>
                  <tr>
                    <th>Site URL</th>
                    <th>User Email</th>
                    <th>Plan</th>
                    <th>Status</th>
                    <th>API Requests</th>
                    <th>AI Requests</th>
                    <th>Plugin / WP</th>
                    <th>Last Seen</th>
                  </tr>
                </thead>
                <tbody>
                  {(wpData?.connections || []).map((c) => (
                    <tr key={c.id}>
                      <td className="fw-semibold text-dark">{c.site_url}</td>
                      <td>{c.user_email}</td>
                      <td className="text-capitalize">{c.plan}</td>
                      <td>
                        <span
                          className={`badge rounded-pill ${
                            c.status === "connected"
                              ? "text-bg-success"
                              : "text-bg-secondary"
                          }`}
                        >
                          {c.status}
                        </span>
                      </td>
                      <td>{c.api_requests}</td>
                      <td>{c.ai_requests}</td>
                      <td>
                        v{c.plugin_version || "1.0.0"} / WP {c.wp_version || "—"}
                      </td>
                      <td>
                        {c.last_seen_at ? new Date(c.last_seen_at).toLocaleString() : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}

      {/* TAB 6: SYSTEM LOGS */}
      {activeTab === "logs" && (
        <section className="content-panel">
          <div className="panel-heading flex-wrap gap-2">
            <div>
              <h5>System Audit Logs ({logsData.total})</h5>
              <p>Real-time MySQL log stream across auth, audits, AI, credits, WordPress, and API errors.</p>
            </div>
            <div className="d-flex flex-wrap gap-2">
              <input
                className="form-control form-control-sm"
                style={{ width: 220 }}
                placeholder="Search message or email..."
                value={logSearch}
                onChange={(e) => setLogSearch(e.target.value)}
              />
              <select
                className="form-select form-select-sm"
                style={{ width: "auto" }}
                value={logEventFilter}
                onChange={(e) => setLogEventFilter(e.target.value)}
              >
                <option value="all">All Events</option>
                <option value="user_login">User Login</option>
                <option value="profile_updated">Profile Updates</option>
                <option value="email_changed">Login Email Changes</option>
                <option value="password_changed">Password Changes</option>
                <option value="user_registration">User Registration</option>
                <option value="website_registration">Website Registration</option>
                <option value="website_deleted">Website Deleted</option>
                <option value="admin_report_deleted">Saved Report Deleted</option>
                <option value="seo_audit">SEO Audits</option>
                <option value="admin_module_audit">Admin Module Audits</option>
                <option value="admin_module_settings">Module Settings Changes</option>
                <option value="report_shared">Share Links Created</option>
                <option value="report_share_stopped">Share Links Turned Off</option>
                <option value="technology_check">Technology Checks</option>
                <option value="ai_request">AI Requests</option>
                <option value="credit_transaction">Credit Transactions</option>
                <option value="wordpress_connection">WordPress Connections</option>
                <option value="wordpress_free_usage">WordPress Free Usage</option>
                <option value="api_error">API Errors</option>
              </select>
            </div>
          </div>

          <div className="table-responsive">
            <table className="table align-middle issue-table mb-0">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Event Type</th>
                  <th>Severity</th>
                  <th>User</th>
                  <th>Source</th>
                  <th>Message</th>
                </tr>
              </thead>
              <tbody>
                {(logsData.logs || []).map((log) => (
                  <tr key={log.id}>
                    <td style={{ whiteSpace: "nowrap" }}>
                      {log.created_at ? new Date(log.created_at).toLocaleString() : "—"}
                    </td>
                    <td>
                      <code>{log.event_type}</code>
                    </td>
                    <td>
                      <span
                        className={`badge rounded-pill ${
                          log.severity === "error"
                            ? "text-bg-danger"
                            : log.severity === "warning"
                            ? "text-bg-warning"
                            : "text-bg-light border text-dark"
                        }`}
                      >
                        {log.severity}
                      </span>
                    </td>
                    <td>{log.user_email || log.user_id || "Public"}</td>
                    <td>{log.source}</td>
                    <td>{log.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
