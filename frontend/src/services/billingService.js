import api from "./api";
import { saveBlob } from "./insightsService";

const data = (request) => request.then((response) => response.data);

export const getPayments = () => data(api.get("/subscription/payments"));
export const getInvoice = (id) => data(api.get(`/subscription/invoices/${id}`));
export const getBillingDetails = () => data(api.get("/subscription/billing-details"));
export const saveBillingDetails = (details) => data(api.put("/subscription/billing-details", details));

// Super admin
export const getAdminPayments = (params) => data(api.get("/admin/payments", { params }));
export const getPaymentSetup = () => data(api.get("/admin/payments/setup"));
export const getAdminInvoice = (id) => data(api.get(`/admin/payments/invoices/${id}`));
export const emailInvoice = (id) => data(api.post(`/admin/payments/invoices/${id}/email`));
export const checkPayment = (id) => data(api.post(`/admin/payments/${id}/check`));
export const refundPayment = (id, body) => data(api.post(`/admin/payments/${id}/refund`, body));
export const downloadInvoices = async (start, end) => {
  const blob = await data(api.get("/admin/payments/export", { params: { start, end }, responseType: "blob" }));
  saveBlob(blob, `invoices-${start}-${end}.csv`);
};

/** 123456 + INR -> "₹1,234.56" (amounts are in paise or cents) */
export const formatAmount = (amount, currency) =>
  new Intl.NumberFormat(currency === "INR" ? "en-IN" : "en-US", { style: "currency", currency }).format(amount / 100);

export const PAYMENT_STATUS = {
  paid: { text: "Paid", cls: "text-bg-success" },
  partly_refunded: { text: "Partly refunded", cls: "text-bg-warning" },
  refunded: { text: "Refunded", cls: "text-bg-secondary" },
  failed: { text: "Failed", cls: "text-bg-danger" },
  open: { text: "Not finished", cls: "text-bg-light border" },
};
