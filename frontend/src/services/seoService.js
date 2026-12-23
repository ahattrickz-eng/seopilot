import api from "./api";

// Start SEO crawling and analysis (non-blocking background job by default)
export const startCrawl = async (website_id, options = {}) => {
  const response = await api.post(
    "/crawler/start",
    {
      website_id,
      async_mode: true,
      ...options,
    },
    {
      timeout: 120000,
    }
  );
  return response.data;
};

// Poll live crawl progress & status
export const getCrawlStatus = async (websiteId) => {
  const response = await api.get(`/crawler/status/${websiteId}`);
  return response.data;
};

// Stop an active crawl gracefully
export const stopCrawl = async (websiteId) => {
  const response = await api.post(`/crawler/stop/${websiteId}`);
  return response.data;
};

// Get the latest SEO report for a website
export const getSeoReport = async (websiteId) => {
  const response = await api.get(`/seo/report/${websiteId}`);
  return response.data;
};

// Get SEO issues for a website (optional severity, category, search, page, limit)
export const getSeoIssues = async (websiteId, params = {}) => {
  const response = await api.get(`/seo/issues/${websiteId}`, { params });
  return response.data;
};

// Get paginated page-wise SEO analysis
export const getSeoPages = async (websiteId, params = {}) => {
  const response = await api.get(`/seo/pages/${websiteId}`, { params });
  return response.data;
};

// Every crawled page of one audit (the API sends at most 200 at a time)
export const getAllSeoPages = async (websiteId, reportId, maxPages = 5000) => {
  const pages = [];
  let total = 0;
  for (let page = 1; pages.length < maxPages; page += 1) {
    const data = await getSeoPages(websiteId, { page, limit: 200, report_id: reportId || undefined });
    total = data.total || 0;
    pages.push(...(data.pages || []));
    if (!data.pages?.length || page >= (data.total_pages || 1)) break;
  }
  return { pages, total };
};

// Get latest Off-Page SEO report
export const getOffPageReport = async (websiteId) => {
  const response = await api.get(`/seo/offpage/${websiteId}`);
  return response.data;
};

// Refresh Off-Page SEO metrics & optional competitor backlink comparison
export const refreshOffPageReport = async (websiteId, competitors = []) => {
  const response = await api.post(
    `/seo/offpage/refresh/${websiteId}`,
    { competitors },
    { timeout: 60000 }
  );
  return response.data;
};

// The modules with enabled/allowed flags for the signed-in user's plan
export const getModuleCatalog = async () => {
  const response = await api.get("/seo/modules");
  return response.data;
};

// Optimization modules (SEO, GEO, AEO, AIO, LLMO, SXO, Local, Technical, Entity, ASO, VSO, VEO, SMO, E-E-A-T) of the latest audit
export const getModuleResults = async (websiteId) => {
  const response = await api.get(`/seo/modules/${websiteId}`);
  return response.data;
};

// AI fix plan for one module, or one check inside it (uses AI credits)
export const getModuleAiFix = async (website_id, module_id, check_id = null) => {
  const response = await api.post(
    "/ai/module-fix",
    { website_id, module_id, check_id },
    { timeout: 180000 }
  );
  return response.data;
};

// Get report history (supports optional website_id, start_date, end_date, sort_by, sort_order)
export const getHistory = async (params = {}) => {
  const response = await api.get("/reports/history", { params });
  return response.data;
};

// Get a single full report by ID (for PDF/CSV export from history)
export const getReportById = async (reportId) => {
  const response = await api.get(`/reports/${reportId}`);
  return response.data;
};

// Share link of one report: read, create (days = 7 | 30 | 90 | null for no end date), turn off
export const getReportShare = async (reportId) => (await api.get(`/reports/${reportId}/share`)).data;
export const createReportShare = async (reportId, days) => (await api.post(`/reports/${reportId}/share`, { days })).data;
export const stopReportShare = async (reportId) => (await api.delete(`/reports/${reportId}/share`)).data;

// A report opened from a share link, without signing in
export const getSharedReport = async (token) =>
  (await api.get(`/shared/${encodeURIComponent(token)}`, { timeout: 60000 })).data;

// Technology stack of a website: from the latest audit, or checked live now (free)
export const getTechnologies = async (websiteId) => (await api.get(`/seo/technologies/${websiteId}`)).data;
export const scanTechnologies = async (websiteId) =>
  (await api.post(`/seo/technologies/${websiteId}/scan`, null, { timeout: 90000 })).data;