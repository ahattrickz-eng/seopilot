const SYMBOLS = { INR: "₹", USD: "$", EUR: "€", GBP: "£" };

export const currencySymbol = (code) => SYMBOLS[String(code || "USD").toUpperCase()] || `${code} `;

/** Format a whole-number plan price, e.g. 2499 + INR -> "₹2,499". */
export const formatPrice = (amount, code = "USD") => {
  const cur = String(code || "USD").toUpperCase();
  const locale = cur === "INR" ? "en-IN" : "en-US";
  return `${currencySymbol(cur)}${Number(amount || 0).toLocaleString(locale)}`;
};
