import api from "./api";

export const getAiStatus = async () => (await api.get("/ai/status")).data;

export const fetchPageHtmlForSolver = async (website_id, page_url) => {
  const response = await api.post(
    "/ai/page-html",
    { website_id, page_url },
    { timeout: 30000 }
  );
  return response.data;
};

export const analyzePageHtml = async (
  website_id,
  source_code,
  page_url = ""
) => {
  const response = await api.post(
    "/ai/analyze-code",
    { website_id, source_code, page_url },
    { timeout: 300000 }
  );
  return response.data;
};

export const applyFixesAndValidate = async (
  website_id,
  source_code,
  page_url = "",
  accepted_suggestions = []
) => {
  const response = await api.post(
    "/ai/apply-fixes",
    { website_id, source_code, page_url, accepted_suggestions },
    { timeout: 60000 }
  );
  return response.data;
};

export const getRecommendations = async (website_id) => {
  const response = await api.post(
    "/ai/recommendations",
    { website_id },
    { timeout: 120000 }
  );
  return response.data;
};

export const solveIssuesWithAi = async (website_id) => {
  const response = await api.post(
    "/ai/solve",
    { website_id },
    { timeout: 300000 }
  );
  return response.data;
};

export const fixSourceCodeWithAi = async (website_id, source_code, file_name = "") => {
  const response = await api.post(
    "/ai/fix-code",
    { website_id, source_code, file_name },
    { timeout: 300000 }
  );
  return response.data;
};

export const askAiAssistant = async (website_id, question) => {
  const response = await api.post(
    "/ai/ask",
    { website_id, question },
    { timeout: 300000 }
  );
  return response.data;
};
