import api from "./api";

export const getCreditBalance = async () => {
  const response = await api.get("/credits/balance");
  return response.data;
};

export const getCreditHistory = async (params = {}) => {
  const response = await api.get("/credits/history", { params });
  return response.data;
};
