
import api from "./api";

// Register a new user
export const registerRequest = async (payload) => {
  const response = await api.post("/auth/register", payload);
  return response.data;
};

// Login existing user
export const loginRequest = async (payload) => {
  const response = await api.post("/auth/login", payload);
  return response.data;
};

// Get currently logged-in user
export const getCurrentUser = async () => {
  const response = await api.get("/auth/me");
  return response.data;
};

// Verify the email OTP sent after registration (returns a session on success)
export const verifyOtpRequest = async (payload) => {
  const response = await api.post("/auth/verify-otp", payload);
  return response.data;
};

// Send a new email OTP
export const resendOtpRequest = async (email) => {
  const response = await api.post("/auth/resend-otp", { email });
  return response.data;
};

// Forgot password: email a reset code, then set a new password with it
export const forgotPasswordRequest = async (email) => {
  const response = await api.post("/auth/forgot-password", { email });
  return response.data;
};

export const resetPasswordRequest = async (payload) => {
  const response = await api.post("/auth/reset-password", payload);
  return response.data;
};

// Own name and company
export const updateProfileRequest = async (payload) => {
  const response = await api.patch("/auth/profile", payload);
  return response.data;
};

// Account security (requires the current password)
export const changePasswordRequest = async (payload) => {
  const response = await api.post("/auth/change-password", payload);
  return response.data;
};

export const changeEmailRequest = async (payload) => {
  const response = await api.post("/auth/change-email", payload);
  return response.data;
};

// 3-step registration
export const registerStartRequest = async (payload) => {
  const response = await api.post("/auth/register/start", payload);
  return response.data;
};

export const registerVerifyRequest = async (payload) => {
  const response = await api.post("/auth/register/verify", payload);
  return response.data;
};

export const registerCompleteRequest = async (payload) => {
  const response = await api.post("/auth/register/complete", payload);
  return response.data;
};
