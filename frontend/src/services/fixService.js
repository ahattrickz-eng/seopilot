import api from "./api";
export const getFixes = async (websiteId) => (await api.get(`/fixes/${websiteId}`)).data;
export const generateFix = async (payload) => (await api.post("/fixes/generate", payload)).data;
export const setFixPlatform = async (websiteId, platform) => (await api.put(`/fixes/${websiteId}/platform`, { platform })).data;
export const applyFix = async (fixId) => (await api.post(`/fixes/${fixId}/apply`)).data;
export const patchCode = async (fixId, payload) => (await api.post(`/fixes/${fixId}/patch`, payload)).data;
export const reopenFix = async (fixId) => (await api.post(`/fixes/${fixId}/reopen`)).data;
