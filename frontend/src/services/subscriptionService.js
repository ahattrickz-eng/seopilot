import api from "./api";

export const getSubscriptionPlans = async () => {
  const response = await api.get("/subscription/plans");
  return response.data;
};

export const getCurrentSubscription = async () => {
  const response = await api.get("/subscription/current");
  return response.data;
};

export const upgradeSubscription = async (plan, billing_cycle = "monthly") => {
  const response = await api.post("/subscription/upgrade", {
    plan,
    billing_cycle,
  });
  return response.data;
};

let checkoutScript = null;
const loadCheckout = () => {
  checkoutScript ||= new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "https://checkout.razorpay.com/v1/checkout.js";
    script.onload = resolve;
    script.onerror = () => { checkoutScript = null; script.remove(); reject(new Error("The payment window could not be loaded. Check your connection and try again.")); };
    document.head.append(script);
  });
  return checkoutScript;
};

/** Opens the payment window. Resolves to null when the person closes it without paying. */
export const payForSubscription = async (plan, billing_cycle = "monthly") => {
  await loadCheckout();
  const { data: order } = await api.post("/subscription/checkout", { plan, billing_cycle });
  const payment = await new Promise((resolve) => {
    new window.Razorpay({
      key: order.key_id,
      order_id: order.order_id,
      amount: order.amount,
      currency: order.currency,
      name: "SEO Pilot",
      description: `${order.plan_name} plan`,
      prefill: { name: order.name, email: order.email },
      theme: { color: "#5856e8" },
      handler: resolve,
      modal: { ondismiss: () => resolve(null) },
    }).open();
  });
  if (!payment) return null;
  const { razorpay_order_id, razorpay_payment_id, razorpay_signature } = payment;
  try {
    return (await api.post("/subscription/checkout/confirm", { razorpay_order_id, razorpay_payment_id, razorpay_signature })).data;
  } catch (error) {
    throw new Error(`${error.message} Please do not pay again: if the money was taken, your plan switches on within a few minutes. Payment ID: ${razorpay_payment_id}`);
  }
};
