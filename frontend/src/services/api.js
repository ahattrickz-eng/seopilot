
import axios from "axios";

const api = axios.create({
  baseURL:
    import.meta.env.VITE_API_BASE_URL ||
    "http://localhost:8000/api",

  timeout: 30000,

  headers: {
    "Content-Type": "application/json",
  },
});

// Attach JWT token to every protected API request
api.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem("seo_token");

    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }

    return config;
  },
  (error) => {
    console.error("Request interceptor error:", error);
    return Promise.reject(error);
  }
);

// Handle API responses and display detailed errors
api.interceptors.response.use(
  (response) => {
    return response;
  },

  (error) => {
    console.error("API Error:", error);
    console.error("API Base URL:", error.config?.baseURL);
    console.error("Request URL:", error.config?.url);
    console.error("Response:", error.response?.data);

    if (error.response) {
      const responseData = error.response.data;

      let message =
        responseData?.detail ||
        responseData?.message ||
        "Server returned an error.";

      if (Array.isArray(message)) {
        message = message.map((item) => item.msg).join(", ");
      } else if (message && typeof message === "object") {
        error.code = message.code;
        error.detail = message;
        message = message.message || "Server returned an error.";
      }

      error.message = message;
    } else if (error.request) {
      error.message =
        "Cannot connect to the backend. Check whether FastAPI is running and the API URL is correct.";
    }

    return Promise.reject(error);
  }
);

export default api;
