import api from "./api";

export const listApiKeys = async () => {
  const response = await api.get("/api-keys");
  return response.data;
};

export const generateApiKey = async (payload) => {
  const response = await api.post("/api-keys/generate", payload);
  return response.data;
};

export const rotateApiKey = async (keyId) => {
  const response = await api.post(`/api-keys/${keyId}/rotate`);
  return response.data;
};

export const revokeApiKey = async (keyId) => {
  const response = await api.delete(`/api-keys/${keyId}`);
  return response.data;
};
