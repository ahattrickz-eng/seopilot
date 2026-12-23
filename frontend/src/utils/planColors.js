// Fixed plan identity colors (validated: chroma, CVD ΔE ≥ 9.9 all pairs, ≥3:1 on white).
// Color follows the plan everywhere; never reorder or reuse these for other series.
export const PLAN_COLORS = {
  basic: "#e0730f",
  professional: "#5856e8",
  business: "#0f9d76",
};

export const PLAN_LABELS = {
  basic: "Basic",
  professional: "Professional",
  business: "Business",
};

export const PLAN_ORDER = ["basic", "professional", "business"];

// Chart chrome: recessive grid/axes, text in text inks (never series color)
export const CHART = {
  grid: "#eef0f4",
  axis: "#98a2b3",
  text: "#475467",
  single: "#5856e8", // one-series charts
};
