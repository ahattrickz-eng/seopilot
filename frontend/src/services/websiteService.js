
import api from "./api";

// Get all websites belonging to the logged-in user
export const getWebsites = async () => {
  const response = await api.get("/websites/");
  return response.data;
};

// Add a new website
export const addWebsite = async (payload) => {
  const response = await api.post("/websites/", payload);
  return response.data;
};

// Delete a website
export const deleteWebsite = async (id) => {
  const response = await api.delete(`/websites/${id}`);
  return response.data;
};
