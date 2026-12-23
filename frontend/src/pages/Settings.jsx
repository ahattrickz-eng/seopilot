import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { BadgeCheck, CreditCard, KeyRound } from "lucide-react";

import ProfileForm from "../components/ProfileForm";
import AccountSecurityTab from "../components/admin/AccountSecurityTab";
import { useAuth } from "../hooks/useAuth";

const day = (value, withTime = false) => {
  const d = new Date(value || NaN);
  if (Number.isNaN(d.getTime())) return "—";
  return withTime
    ? d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })
    : d.toLocaleDateString(undefined, { dateStyle: "medium" });
};

const SERVICE = {
  checking: ["text-muted", "Checking..."],
  online: ["text-success", "Working"],
  offline: ["text-danger", "Not reachable. Try again in a few minutes."],
};

function Field({ label, children }) {
  return (
    <div className="settings-field">
      <span>{label}</span>
      <strong>{children}</strong>
    </div>
  );
}

export default function Settings() {
  const { user, subscription, credits, refreshUser } = useAuth();
  const [service, setService] = useState("checking");

  useEffect(() => {
    let active = true;
    refreshUser().then((fresh) => active && setService(fresh ? "online" : "offline"));
    return () => {
      active = false;
    };
  }, [refreshUser]);

  const [serviceTone, serviceText] = SERVICE[service];

  return (
    <div className="fade-in">
      <div className="page-heading">
        <div>
          <span className="eyebrow">PREFERENCES</span>
          <h2>Settings</h2>
          <p>Update your details, login email and password.</p>
        </div>
      </div>

      <div className="row g-3 mb-3">
        <div className="col-12 col-lg-6">
          <ProfileForm />
        </div>
        <div className="col-12 col-lg-6">
          <section className="content-panel h-100 settings-account">
            <div className="panel-heading"><div><h5><BadgeCheck size={17} className="me-2" />Account and plan</h5></div></div>
            <Field label="Email">{user?.email}</Field>
            <Field label="Email confirmed">{user?.email_verified === false ? "No" : "Yes"}</Field>
            <Field label="Member since">{day(user?.created_at)}</Field>
            <Field label="Last sign-in">{day(user?.last_login, true)}</Field>
            <Field label="Plan">{subscription?.plan_name || "Basic"}{subscription?.is_expired ? " (expired)" : ""}</Field>
            <Field label={subscription?.is_expired ? "Ended on" : "Valid until"}>
              {subscription?.expires_at ? day(subscription.expires_at) : "No end date"}
            </Field>
            <Field label="AI credits left">{credits.remaining}</Field>
            <Field label="SEO Pilot service"><span className={serviceTone}>{serviceText}</span></Field>
            <div className="d-flex flex-wrap gap-2 mt-3">
              <Link to="/billing" className="btn btn-sm btn-primary"><CreditCard size={14} /> Manage plan and credits</Link>
              <Link to="/api-keys" className="btn btn-sm btn-outline-secondary"><KeyRound size={14} /> API keys and WordPress</Link>
            </div>
          </section>
        </div>
      </div>

      <AccountSecurityTab embedded />
    </div>
  );
}