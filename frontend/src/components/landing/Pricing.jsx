import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Check } from "lucide-react";
import { useAuth } from "../../hooks/useAuth";
import { getSubscriptionPlans } from "../../services/subscriptionService";
import { formatPrice } from "../../utils/money";

const FALLBACK_PLANS = [
  {
    name: "Basic",
    featured: false,
    monthly: 0,
    annual: 0,
    creditsLabel: "0 AI Credits (Standard SEO Only)",
    description:
      "Ideal for personal sites getting started with standard technical SEO analysis and downloadable reports.",
    features: [
      "Maximum 2 registered websites",
      "Maximum 2 SEO reports",
      "Standard SEO Analysis & Issue Detection",
      "Report Generation & Report Download (PDF/CSV)",
      "Free WordPress Plugin (No login required)",
    ],
  },
  {
    name: "Professional",
    featured: true,
    monthly: 29,
    annual: 24,
    creditsLabel: "100 Initial AI Credits",
    description:
      "Designed for growing sites and marketers who need AI recommendations, optimization, and WordPress Premium.",
    features: [
      "100 Initial AI Credits included",
      "Up to 10 registered websites",
      "Unlimited Premium SEO Reports",
      "AI Recommendations, SEO Optimization & Content Suggestions",
      "WordPress Premium Integration (API Key)",
      "Complete Credit Usage History",
    ],
  },
  {
    name: "Business",
    featured: false,
    monthly: 79,
    annual: 64,
    creditsLabel: "500 Initial AI Credits",
    description:
      "Built for agencies and high-volume teams managing portfolios of domains with full AI automation.",
    features: [
      "500 Initial AI Credits included",
      "Up to 50 registered websites",
      "All Professional Features + Advanced SEO Reports",
      "Full Premium AI Access & Advanced Recommendations",
      "AI Optimization & AI Content Suggestions",
      "Multi-Site WordPress Premium Integration",
    ],
  },
];

export default function Pricing() {
  const { isAuthenticated } = useAuth();
  const [billing, setBilling] = useState("monthly");
  const [plans, setPlans] = useState(FALLBACK_PLANS);
  const [currency, setCurrency] = useState("USD");

  // Prices, credits and limits come from Admin -> Platform Settings
  useEffect(() => {
    let alive = true;
    getSubscriptionPlans()
      .then((data) => {
        if (!alive || !data?.plans?.length) return;
        setCurrency(data.currency || data.plans[0].currency || "USD");
        setPlans(
          data.plans.map((p) => ({
            name: p.name,
            featured: p.id === "professional",
            monthly: p.price_monthly,
            annual: p.price_annual,
            creditsLabel: p.initial_credits > 0
              ? `${p.initial_credits} Initial AI Credits`
              : "Standard SEO (no AI credits)",
            description: p.description,
            features: p.highlights || [],
          }))
        );
      })
      .catch(() => {}); // keep the built-in plans if the API is unreachable
    return () => { alive = false; };
  }, []);

  return (
    <section id="pricing" className="sp-section sp-section--subtle">
      <div className="sp-container">
        <div className="sp-section-header">
          <span className="sp-eyebrow">Transparent Plans</span>
          <h2>Simple, Scalable Pricing for Every Website</h2>
          <p>
            Start free with Basic or unlock AI-powered SEO fixes (Claude & ChatGPT), credits, and WordPress Premium with Professional or Business.
          </p>
        </div>

        <div className="sp-pricing-controls">
          <div
            className="sp-billing-toggle"
            role="group"
            aria-label="Billing period"
          >
            <button
              type="button"
              className={`sp-billing-btn ${
                billing === "monthly" ? "sp-billing-btn--active" : ""
              }`}
              onClick={() => setBilling("monthly")}
            >
              Monthly
            </button>
            <button
              type="button"
              className={`sp-billing-btn ${
                billing === "annual" ? "sp-billing-btn--active" : ""
              }`}
              onClick={() => setBilling("annual")}
            >
              Annual <span className="sp-save-chip">Save ~20%</span>
            </button>
          </div>
        </div>

        <div className="sp-pricing-grid">
          {plans.map((plan) => {
            const price = billing === "monthly" ? plan.monthly : plan.annual;
            return (
              <div
                key={plan.name}
                className={`sp-plan-card ${
                  plan.featured ? "sp-plan-card--featured" : ""
                }`}
              >
                {plan.featured && (
                  <span className="sp-plan-badge">Most Popular</span>
                )}

                <h3>{plan.name}</h3>
                <p className="sp-plan-desc">{plan.description}</p>

                <div className="sp-plan-price">
                  <strong>{formatPrice(price, currency)}</strong>
                  <span>/ month</span>
                </div>
                <p className="sp-plan-sample-note">
                  {plan.creditsLabel}
                </p>

                <ul className="sp-plan-features">
                  {plan.features.map((feat) => (
                    <li key={feat}>
                      <Check size={16} />
                      <span>{feat}</span>
                    </li>
                  ))}
                </ul>

                <Link
                  to={isAuthenticated ? "/billing" : "/register"}
                  className={`sp-btn ${
                    plan.featured ? "sp-btn--primary" : "sp-btn--secondary"
                  }`}
                >
                  {isAuthenticated ? `Select ${plan.name}` : "Get Started"}{" "}
                  <ArrowRight size={15} />
                </Link>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
