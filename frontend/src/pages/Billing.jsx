import { useCallback, useEffect, useState } from "react";
import {
  Check,
  Coins,
  CreditCard,
  History,
  RefreshCw,
  ShieldCheck,
  Sparkles,
} from "lucide-react";

import { useAuth } from "../hooks/useAuth";
import {
  getCurrentSubscription,
  getSubscriptionPlans,
  payForSubscription,
  upgradeSubscription,
} from "../services/subscriptionService";
import { getCreditBalance, getCreditHistory } from "../services/creditService";
import Loading from "../components/Loading";
import PaymentSection from "../components/billing/PaymentSection";
import StatCard from "../components/StatCard";
import { formatPrice } from "../utils/money";

export default function Billing() {
  const { refreshUser } = useAuth();
  const [plans, setPlans] = useState([]);
  const [paymentsReady, setPaymentsReady] = useState(false);
  const [current, setCurrent] = useState(null);
  const [balance, setBalance] = useState(null);
  const [transactions, setTransactions] = useState([]);
  const [billingCycle, setBillingCycle] = useState("monthly");
  const [loading, setLoading] = useState(true);
  const [upgradingPlan, setUpgradingPlan] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const loadData = useCallback(async () => {
    setError("");
    try {
      const [plansData, curData, balData, histData] = await Promise.all([
        getSubscriptionPlans(),
        getCurrentSubscription(),
        getCreditBalance(),
        getCreditHistory({ limit: 50 }),
      ]);
      setPlans(plansData.plans || []);
      setPaymentsReady(Boolean(plansData.payments_ready));
      setCurrent(curData);
      setBalance(balData);
      setTransactions(histData.transactions || []);
    } catch (err) {
      setError(err.message || "Unable to load subscription details.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleSelectPlan = async (planId) => {
    setUpgradingPlan(planId);
    setError("");
    setSuccess("");
    try {
      const price = plans.find((p) => p.id === planId)?.price_monthly;
      const pay = paymentsReady && price > 0;
      const res = await (pay ? payForSubscription : upgradeSubscription)(planId, billingCycle);
      if (!res) return; // the payment window was closed
      setSuccess(res.message || "Subscription updated successfully.");
      await Promise.all([loadData(), refreshUser()]);
    } catch (err) {
      setError(err.message || "Could not update subscription.");
    } finally {
      setUpgradingPlan("");
    }
  };

  if (loading) {
    return <Loading label="Loading subscription & credits..." />;
  }

  const sub = current?.subscription || {};
  const usage = current?.usage || {};
  const costs = balance?.credit_costs || current?.credit_costs || {};
  const activePlan = sub.effective_plan || "basic";

  return (
    <div className="fade-in">
      <div className="page-heading">
        <div>
          <span className="eyebrow">SUBSCRIPTION &amp; CREDITS</span>
          <h2>Plan &amp; Credit Management</h2>
          <p>
            Manage your SEOPilot subscription tier, monitor AI credit balances, and inspect your credit ledger.
          </p>
        </div>
        <button
          type="button"
          className="btn btn-sm btn-outline-secondary"
          onClick={() => loadData()}
        >
          <RefreshCw size={14} /> Refresh
        </button>
      </div>

      {error && <div className="alert alert-danger">{error}</div>}
      {success && <div className="alert alert-success">{success}</div>}

      {/* Credit & Quota KPI Strip */}
      <div className="stats-grid mb-4">
        <StatCard
          label="Active Plan"
          value={sub.plan_name || "Basic"}
          note={
            sub.expires_at
              ? `Active until ${new Date(sub.expires_at).toLocaleDateString()}`
              : "Free Forever"
          }
          icon={CreditCard}
        />
        <StatCard
          label="Remaining AI Credits"
          value={balance?.remaining_credits ?? 0}
          note={`Issued: ${balance?.initial_credits ?? 0} · Used: ${balance?.used_credits ?? 0}`}
          icon={Coins}
          tone="purple"
        />
        <StatCard
          label="Websites Used"
          value={`${usage.websites_used ?? 0} / ${
            usage.websites_limit > 0 ? usage.websites_limit : "∞"
          }`}
          note="Configured plan website limit"
          icon={ShieldCheck}
          tone="green"
        />
        <StatCard
          label="SEO Reports Used"
          value={`${usage.reports_used ?? 0} / ${
            usage.reports_limit > 0 ? usage.reports_limit : "∞"
          }`}
          note="Configured plan report limit"
          icon={Sparkles}
          tone="orange"
        />
      </div>

      {/* Pricing Plans Selector */}
      <section className="content-panel mb-4">
        <div className="panel-heading flex-wrap gap-2">
          <div>
            <h5>Available Subscription Plans</h5>
            <p>Upgrade immediately to unlock Google Gemini AI tools, credits, and WordPress Premium access.</p>
          </div>
          <div className="btn-group btn-group-sm" role="group">
            <button
              type="button"
              className={`btn ${billingCycle === "monthly" ? "btn-primary" : "btn-outline-secondary"}`}
              onClick={() => setBillingCycle("monthly")}
            >
              Monthly
            </button>
            <button
              type="button"
              className={`btn ${billingCycle === "annual" ? "btn-primary" : "btn-outline-secondary"}`}
              onClick={() => setBillingCycle("annual")}
            >
              Annual (Save ~20%)
            </button>
          </div>
        </div>

        <div className="row g-3">
          {plans.map((plan) => {
            const isCurrent = activePlan === plan.id && !sub.is_expired;
            const price = billingCycle === "annual" ? plan.price_annual : plan.price_monthly;
            return (
              <div className="col-md-4" key={plan.id}>
                <div
                  className={`h-100 p-4 rounded-3 border d-flex flex-column ${
                    plan.id === "professional"
                      ? "border-primary bg-light bg-opacity-50"
                      : "bg-white"
                  }`}
                >
                  <div className="d-flex justify-content-between align-items-center mb-2">
                    <h5 className="mb-0">{plan.name}</h5>
                    <span
                      className={`badge rounded-pill ${
                        isCurrent
                          ? "text-bg-success"
                          : plan.id === "professional"
                          ? "text-bg-primary"
                          : "text-bg-secondary"
                      }`}
                    >
                      {isCurrent ? "Current Plan" : plan.badge}
                    </span>
                  </div>
                  <p className="text-muted small mb-3">{plan.description}</p>
                  <div className="mb-3">
                    <span className="fs-2 fw-bold">{formatPrice(price, plan.currency)}</span>
                    <span className="text-muted small"> / month</span>
                    {plan.initial_credits > 0 && (
                      <div className="small fw-semibold text-primary mt-1">
                        Includes {plan.initial_credits} Initial AI Credits
                      </div>
                    )}
                  </div>
                  <ul className="list-unstyled small mb-4 flex-grow-1">
                    {(plan.highlights || []).map((h) => (
                      <li key={h} className="d-flex align-items-start gap-2 mb-2">
                        <Check size={15} className="text-success flex-shrink-0 mt-1" />
                        <span>{h}</span>
                      </li>
                    ))}
                  </ul>
                  <button
                    type="button"
                    className={`btn w-100 ${
                      isCurrent
                        ? "btn-outline-success"
                        : plan.id === "professional"
                        ? "btn-primary"
                        : "btn-outline-primary"
                    }`}
                    disabled={Boolean(upgradingPlan)}
                    onClick={() => handleSelectPlan(plan.id)}
                  >
                    {upgradingPlan === plan.id
                      ? "Activating..."
                      : isCurrent
                      ? plan.id === "basic"
                        ? "Active Free Plan"
                        : "Renew / Top Up Credits"
                      : `Choose ${plan.name}`}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      <PaymentSection paymentsReady={paymentsReady} refresh={current} />

      {/* AI Operation Credit Costs */}
      {Object.keys(costs).length > 0 && (
        <section className="content-panel mb-4">
          <div className="panel-heading">
            <div>
              <h5>Configured AI Operation Credit Costs</h5>
              <p>Credits are deducted atomically only when an AI operation succeeds. Failed calls are never charged.</p>
            </div>
          </div>
          <div className="d-flex flex-wrap gap-2">
            {Object.entries(costs).map(([op, cost]) => (
              <span key={op} className="badge text-bg-light border text-dark p-2">
                {op.replaceAll("_", " ")}: <strong className="text-primary">{cost} credits</strong>
              </span>
            ))}
          </div>
        </section>
      )}

      {/* Credit Transaction History */}
      <section className="content-panel">
        <div className="panel-heading">
          <div>
            <h5>
              <History size={16} className="me-1 text-primary" />
              Credit Usage History
            </h5>
            <p>Complete auditable transaction log stored in MySQL.</p>
          </div>
        </div>

        {transactions.length > 0 ? (
          <div className="table-responsive">
            <table className="table align-middle issue-table mb-0">
              <thead>
                <tr>
                  <th>Date &amp; Time</th>
                  <th>Operation</th>
                  <th>Source</th>
                  <th>Before</th>
                  <th>Deducted / Added</th>
                  <th>After</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {transactions.map((tx) => (
                  <tr key={tx.id}>
                    <td style={{ whiteSpace: "nowrap" }}>
                      {tx.created_at ? new Date(tx.created_at).toLocaleString() : "—"}
                    </td>
                    <td className="fw-semibold text-dark">
                      {tx.operation_name.replaceAll("_", " ")}
                    </td>
                    <td>
                      <span className="badge text-bg-light border text-dark">
                        {tx.source}
                      </span>
                    </td>
                    <td>{tx.credits_before}</td>
                    <td>
                      {tx.transaction_type === "credit_grant" ? (
                        <span className="text-success fw-bold">+{tx.credits_added}</span>
                      ) : (
                        <span className="text-danger fw-bold">-{tx.credits_deducted}</span>
                      )}
                    </td>
                    <td className="fw-bold">{tx.credits_after}</td>
                    <td>
                      <span
                        className={`badge rounded-pill ${
                          tx.status === "completed"
                            ? "text-bg-success"
                            : tx.status === "failed_refunded"
                            ? "text-bg-warning"
                            : "text-bg-secondary"
                        }`}
                      >
                        {tx.status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty-state py-3">
            No credit transactions recorded yet. Upgrade to Professional or Business to receive AI credits.
          </div>
        )}
      </section>
    </div>
  );
}
