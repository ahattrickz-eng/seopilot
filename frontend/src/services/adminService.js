import api from "./api";

export const getAdminDashboard = async () => {
  const response = await api.get("/admin/dashboard");
  return response.data;
};

export const getAdminUsers = async (params = {}) => {
  const response = await api.get("/admin/users", { params });
  return response.data;
};

export const getAdminWebsites = async (params = {}) => {
  const response = await api.get("/admin/websites", { params });
  return response.data;
};

export const getAdminCredits = async (params = {}) => {
  const response = await api.get("/admin/credits", { params });
  return response.data;
};

export const getAdminAiUsage = async (params = {}) => {
  const response = await api.get("/admin/ai-usage", { params });
  return response.data;
};

export const getAdminWordPress = async (params = {}) => {
  const response = await api.get("/admin/wordpress-connections", { params });
  return response.data;
};

export const getAdminLogs = async (params = {}) => {
  const response = await api.get("/admin/logs", { params });
  return response.data;
};

export const getAdminUserDetail = async (userId) => {
  const response = await api.get(`/admin/users/${userId}`);
  return response.data;
};

export const adminCreateUser = async (payload) => {
  const response = await api.post("/admin/users", payload);
  return response.data;
};

export const adminUpdateUserStatus = async (userId, status) => {
  const response = await api.patch(`/admin/users/${userId}/status`, { status });
  return response.data;
};

export const adminUpdateUserPlan = async (userId, plan, billing_cycle = "monthly") => {
  const response = await api.patch(`/admin/users/${userId}/plan`, { plan, billing_cycle });
  return response.data;
};

export const adminAdjustCredits = async (userId, amount, reason = "") => {
  const response = await api.post(`/admin/users/${userId}/credits`, { amount, reason });
  return response.data;
};

export const adminSetUserEmail = async (userId, email, notify = true) => {
  const response = await api.patch(`/admin/users/${userId}/email`, { email, notify });
  return response.data;
};

export const adminSetUserPassword = async (userId, password, notify = true) => {
  const response = await api.post(`/admin/users/${userId}/password`, { password, notify });
  return response.data;
};

export const adminUpdateUserRole = async (userId, role) => {
  const response = await api.patch(`/admin/users/${userId}/role`, { role });
  return response.data;
};

export const adminVerifyUserEmail = async (userId) => {
  const response = await api.post(`/admin/users/${userId}/verify-email`);
  return response.data;
};

export const adminDeleteUser = async (userId) => {
  const response = await api.delete(`/admin/users/${userId}`);
  return response.data;
};

export const getAdminRegistrations = async (days = 30) => {
  const response = await api.get("/admin/registrations", { params: { days } });
  return response.data;
};

export const getAdminCompanies = async (params = {}) => {
  const response = await api.get("/admin/companies", { params });
  return response.data;
};

export const adminUpdateUserCompany = async (userId, company) => {
  const response = await api.patch(`/admin/users/${userId}/company`, { company });
  return response.data;
};

export const getAdminAnalytics = async (params = {}) => {
  const response = await api.get("/admin/analytics", { params });
  return response.data;
};

export const getAdminSubscriptions = async (params = {}) => {
  const response = await api.get("/admin/subscriptions", { params });
  return response.data;
};

export const adminExtendSubscription = async (userId, days) => {
  const response = await api.post(`/admin/subscriptions/${userId}/extend`, { days });
  return response.data;
};

export const adminCreditAllotment = async (payload) => {
  const response = await api.post("/admin/credit-allotment", payload);
  return response.data;
};

export const getAdminAllotmentHistory = async () => {
  const response = await api.get("/admin/credit-allotment/history");
  return response.data;
};

export const getSubscriptionPlansForAdmin = async () => {
  const response = await api.get("/subscription/plans");
  return response.data;
};

export const getAdminReportCatalog = async () => {
  const response = await api.get("/admin/reports-centre");
  return response.data;
};

export const runAdminReport = async (key, params = {}) => {
  const response = await api.get(`/admin/reports-centre/${key}`, { params });
  return response.data;
};

/** Downloads a report as CSV through the authenticated API client. */
export const downloadAdminReportCsv = async (key, params = {}) => {
  const response = await api.get(`/admin/reports-centre/${key}`, {
    params: { ...params, format: "csv" },
    responseType: "blob",
  });
  const disposition = response.headers?.["content-disposition"] || "";
  const match = disposition.match(/filename="([^"]+)"/);
  const url = URL.createObjectURL(response.data);
  const a = document.createElement("a");
  a.href = url;
  a.download = match ? match[1] : `seopilot-${key}.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
};

// Saved audit reports (files in the backend report folder)
export const getAdminReportFiles = async (params = {}) => {
  const response = await api.get("/admin/report-files", { params });
  return response.data;
};

const fetchReportFile = (reportId, kind) =>
  api.get(`/admin/report-files/${reportId}/${kind}`, { responseType: "blob", timeout: 120000 });

export const downloadAdminReportFile = async (reportId, kind) => {
  const response = await fetchReportFile(reportId, kind);
  const match = (response.headers?.["content-disposition"] || "").match(/filename="([^"]+)"/);
  const url = URL.createObjectURL(response.data);
  const a = document.createElement("a");
  a.href = url;
  a.download = match ? match[1] : `seo-report-${reportId}.${kind}`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
};

/** Opens the readable report in a new tab. The tab is opened first so pop-up blockers allow it. */
export const viewAdminReportFile = async (reportId) => {
  const tab = window.open("", "_blank");
  if (!tab) throw new Error("Your browser blocked the new tab. Allow pop-ups, or download the HTML file.");
  try {
    const response = await fetchReportFile(reportId, "html");
    const url = URL.createObjectURL(response.data);
    tab.location.href = url;
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (err) {
    tab.close();
    throw err;
  }
};

export const adminDeleteReportFiles = async (reportId) => {
  const response = await api.delete(`/admin/report-files/${reportId}`);
  return response.data;
};

// Optimization modules: on/off + plan access, and stats across customers
export const getModuleConfig = async () => {
  const response = await api.get("/admin/modules/config");
  return response.data;
};

export const saveModuleConfig = async (modules) => {
  const response = await api.put("/admin/modules/config", { modules });
  return response.data;
};

// Admin: audit & fix any website's modules (audits are saved to the owner; AI fixes use no credits)
export const adminGetWebsiteModules = async (websiteId) => {
  const response = await api.get(`/admin/websites/${websiteId}/modules`);
  return response.data;
};

export const adminRunModuleAudit = async (websiteId, modules, max_pages = 25) => {
  const response = await api.post(`/admin/websites/${websiteId}/modules/audit`, { modules, max_pages });
  return response.data;
};

export const adminGetModuleAuditStatus = async (websiteId) => {
  const response = await api.get(`/admin/websites/${websiteId}/modules/status`);
  return response.data;
};

export const adminModuleAiFix = async (websiteId, module_id, check_id = null) => {
  const response = await api.post(
    `/admin/websites/${websiteId}/modules/ai-fix`,
    { module_id, check_id },
    { timeout: 180000 }
  );
  return response.data;
};

export const getModuleStats = async (days = 90) => {
  const response = await api.get("/admin/modules/stats", { params: { days } });
  return response.data;
};

export const getAdminSettings = async () => {
  const response = await api.get("/admin/settings");
  return response.data;
};

export const saveAdminSettings = async ({ values = {}, clear = [] }) => {
  const response = await api.put("/admin/settings", { values, clear });
  return response.data;
};

export const testAdminSetting = async (target, values = {}) => {
  const response = await api.post(`/admin/settings/test/${target}`, { values });
  return response.data;
};

// Report links shared by customers
export const getAdminShares = async (params = {}) => {
  const response = await api.get("/admin/shares", { params });
  return response.data;
};

export const adminStopShare = async (reportId) => {
  const response = await api.delete(`/admin/shares/${reportId}`);
  return response.data;
};

export const adminScanTechnologies = async (websiteId) => {
  const response = await api.post(`/admin/websites/${websiteId}/technologies/scan`, null, { timeout: 120000 });
  return response.data;
};

export const getAdminWebsiteDetail = async (websiteId) => {
  const response = await api.get(`/admin/websites/${websiteId}`);
  return response.data;
};
