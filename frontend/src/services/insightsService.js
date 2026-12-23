import api from "./api";

const SLOW = { timeout: 120000 }; // connecting to an outside source can take a while

/** Errors of file downloads arrive as a Blob: read the message out of it. */
async function download(request, fallbackName) {
  try {
    const response = await request;
    const header = response.headers["content-disposition"] || "";
    const encoded = header.match(/filename\*=UTF-8''([^;]+)/);
    saveBlob(response.data, encoded ? decodeURIComponent(encoded[1]) : fallbackName);
  } catch (error) {
    if (error.response?.data instanceof Blob) {
      const body = await error.response.data.text();
      let message = "The export failed.";
      try { message = JSON.parse(body).detail || message; } catch { /* not JSON */ }
      throw new Error(message);
    }
    throw error;
  }
}

export function saveBlob(blob, name) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 10000);
}

// Data sources
export const getConnectors = async () => (await api.get("/insights/connectors")).data.connectors;
export const getSources = async () => (await api.get("/insights/sources")).data.sources;
export const getSource = async (id) => (await api.get(`/insights/sources/${id}`, SLOW)).data;
export const testSource = async (body) => (await api.post("/insights/sources/test", body, SLOW)).data;
export const createSource = async (body) => (await api.post("/insights/sources", body, SLOW)).data.source;
export const updateSource = async (id, body) => (await api.patch(`/insights/sources/${id}`, body, SLOW)).data.source;
export const saveFields = async (id, fields) => (await api.put(`/insights/sources/${id}/fields`, { fields })).data.source;
export const checkFormula = async (id, formula) => (await api.post(`/insights/sources/${id}/formula`, { formula })).data;
export const refreshSource = async (id) => (await api.post(`/insights/sources/${id}/refresh`, null, SLOW)).data.source;
export const deleteSource = async (id) => (await api.delete(`/insights/sources/${id}`)).data;
export const uploadSource = async (file, { name = "", option = "", replace = "" } = {}) =>
  (await api.post("/insights/sources/upload", file, {
    ...SLOW,
    params: { filename: file.name, name, option, replace },
    headers: { "Content-Type": "application/octet-stream" },
  })).data.source;

// Google accounts
export const getGoogleAccounts = async () => (await api.get("/insights/google/accounts")).data;
export const startGoogle = async (connector) => (await api.post("/insights/google/start", { connector })).data.url;
export const finishGoogle = async (state, code) => (await api.post("/insights/google/finish", { state, code }, SLOW)).data.account;
export const getGoogleChoices = async (id, connector) => (await api.get(`/insights/google/accounts/${id}/choices`, { ...SLOW, params: { connector } })).data.choices;
export const disconnectGoogle = async (id) => (await api.delete(`/insights/google/accounts/${id}`)).data;

// Dashboards
export const createStarter = async (sourceId) => (await api.post(`/insights/sources/${sourceId}/dashboard`, null, SLOW)).data.dashboard;
export const getTemplates = async () => (await api.get("/insights/templates")).data.templates;
export const getDashboards = async () => (await api.get("/insights/dashboards")).data.dashboards;
export const getDashboard = async (id) => (await api.get(`/insights/dashboards/${id}`)).data.dashboard;
export const createDashboard = async (body) => (await api.post("/insights/dashboards", body, SLOW)).data.dashboard;
export const saveDashboard = async (id, body) => (await api.put(`/insights/dashboards/${id}`, body)).data.dashboard;
export const duplicateDashboard = async (id) => (await api.post(`/insights/dashboards/${id}/duplicate`)).data.dashboard;
export const deleteDashboard = async (id) => (await api.delete(`/insights/dashboards/${id}`)).data;

// Share link and scheduled email
export const shareDashboard = async (id, days) => (await api.post(`/insights/dashboards/${id}/share`, { days })).data.share;
export const stopSharing = async (id) => (await api.delete(`/insights/dashboards/${id}/share`)).data.share;
export const getSchedule = async (id) => (await api.get(`/insights/dashboards/${id}/schedule`)).data;
export const saveSchedule = async (id, body) => (await api.put(`/insights/dashboards/${id}/schedule`, body)).data;
export const deleteSchedule = async (id) => (await api.delete(`/insights/dashboards/${id}/schedule`)).data;
export const sendReportNow = async (id) => (await api.post(`/insights/dashboards/${id}/schedule/send`, null, SLOW)).data;

/** Where a dashboard gets its numbers: signed in, the widget itself is sent. */
export const ownerData = {
  query: async (widget, page, state) =>
    (await api.post("/insights/query", { widget, page: page.widgets, state }, { timeout: 60000 })).data,
  export: (kind, widget, page, state) =>
    download(api.post(`/insights/export/${kind}`, { widget, page: page.widgets, state }, { responseType: "blob", timeout: 60000 }), `data.${kind}`),
};

/** ...and through a share link only the ids of what the owner saved. */
export const getShared = async (token) => (await api.get(`/insights/shared/${encodeURIComponent(token)}`)).data;
export const sharedData = (token) => {
  const base = `/insights/shared/${encodeURIComponent(token)}`;
  const body = (widget, page, state) => ({ page_id: page.id, widget_id: widget.id, state });
  return {
    query: async (widget, page, state) => (await api.post(`${base}/query`, body(widget, page, state), { timeout: 60000 })).data,
    export: (kind, widget, page, state) =>
      download(api.post(`${base}/export/${kind}`, body(widget, page, state), { responseType: "blob", timeout: 60000 }), `data.${kind}`),
  };
};
