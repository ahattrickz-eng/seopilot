import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ChevronDown, Coins, CreditCard, Globe, LogOut, ScrollText, Settings, Shield, UserCog } from "lucide-react";

import { useAuth } from "../hooks/useAuth";
import { getAdminDashboard } from "../services/adminService";
import { getCreditHistory } from "../services/creditService";
import { getCurrentSubscription } from "../services/subscriptionService";

const day = (value) => {
  const d = new Date(value || NaN);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
};
const limitText = (used, limit) => `${used ?? 0} of ${limit > 0 ? limit : "unlimited"}`;
const operation = (name) => {
  const text = String(name || "AI request").replaceAll("_", " ").replace(/^ai /i, "AI ");
  return text.charAt(0).toUpperCase() + text.slice(1);
};

function creditChange(tx) {
  if (tx.status === "failed_refunded") return "Not charged";
  if (tx.transaction_type === "credit_grant") return `+${tx.credits_added}`;
  return tx.credits_deducted ? `-${tx.credits_deducted}` : "Free";
}

function Row({ label, children }) {
  return (
    <div className="topmenu-row">
      <span>{label}</span>
      <strong>{children}</strong>
    </div>
  );
}

function PlanPanel({ subscription, credits }) {
  const [usage, setUsage] = useState(null);
  const [recent, setRecent] = useState(null);
  const [failed, setFailed] = useState(false);

  // Fresh numbers every time the box opens
  useEffect(() => {
    let active = true;
    getCurrentSubscription()
      .then((d) => active && setUsage(d.usage || {}))
      .catch(() => active && setFailed(true));
    getCreditHistory({ limit: 3 })
      .then((d) => active && setRecent(d.transactions || []))
      .catch(() => active && setFailed(true));
    return () => {
      active = false;
    };
  }, []);

  const left = credits?.remaining ?? 0;
  const used = credits?.used ?? 0;
  const total = left + used;

  return (
    <>
      <div className="topmenu-head">
        <strong>{subscription?.plan_name || "Basic"} plan</strong>
        <span className={`topmenu-state ${subscription?.is_expired ? "is-bad" : ""}`}>
          {subscription?.is_expired ? "Expired" : "Active"}
        </span>
      </div>

      <div className="topmenu-credits">
        <strong>{left}</strong> AI credits left
        {total > 0 && (
          <>
            <div className="topmenu-bar" aria-hidden="true">
              <span style={{ width: `${(left / total) * 100}%` }} />
            </div>
            <small>{used} used</small>
          </>
        )}
      </div>

      <Row label={subscription?.is_expired ? "Ended on" : "Valid until"}>
        {subscription?.expires_at ? day(subscription.expires_at) : "No end date"}
      </Row>
      <Row label="Websites">{usage ? limitText(usage.websites_used, usage.websites_limit) : "…"}</Row>
      <Row label="Audit reports">{usage ? limitText(usage.reports_used, usage.reports_limit) : "…"}</Row>

      {recent?.length > 0 && (
        <div className="topmenu-recent">
          <span className="topmenu-label">Latest credit activity</span>
          {recent.map((tx) => (
            <div key={tx.id} className="topmenu-row">
              <span>
                {operation(tx.operation_name)}
                <small>{day(tx.created_at)}</small>
              </span>
              <strong>{creditChange(tx)}</strong>
            </div>
          ))}
        </div>
      )}
      {failed && <p className="topmenu-note">Some details could not be loaded. Close and open this again.</p>}

      <Link to="/billing" className="btn btn-sm btn-primary w-100 mt-2">
        Manage plan and credits
      </Link>
    </>
  );
}

/** Super admin: the platform in numbers, in place of a plan. */
function PlatformPanel() {
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    getAdminDashboard()
      .then((d) => active && setData(d.overview || {}))
      .catch(() => active && setFailed(true));
    return () => {
      active = false;
    };
  }, []);

  const rows = [
    ["Registered users", "total_registered_users"],
    ["Active in 30 days", "active_users"],
    ["Websites", "total_websites_registered"],
    ["Audit reports", "total_seo_reports"],
    ["AI requests", "total_ai_requests"],
    ["Credits used", "total_credits_used"],
    ["Credits left", "total_remaining_credits"],
    ["Failed crawls", "failed_crawls"],
  ];
  return (
    <>
      <div className="topmenu-head">
        <strong>Platform now</strong>
      </div>
      {failed ? (
        <p className="topmenu-note">The numbers could not be loaded. Close and open this again.</p>
      ) : (
        rows.map(([label, key]) => (
          <Row key={key} label={label}>{data ? (data[key] ?? 0).toLocaleString() : "…"}</Row>
        ))
      )}
      <Link to="/admin/overview" className="btn btn-sm btn-primary w-100 mt-2">
        Open overview
      </Link>
    </>
  );
}

/** Plan, account and sign-out buttons of the top bar. Each opens a small details box. */
export default function TopbarMenus() {
  const { user, logout, subscription, credits, isSuperAdmin, refreshUser } = useAuth();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(""); // "plan" | "account" | "signout"
  const box = useRef(null);
  const opener = useRef(null);

  useEffect(() => setOpen(""), [pathname]);

  useEffect(() => {
    if (!open) return undefined;
    const outside = (e) => {
      if (!box.current?.contains(e.target)) setOpen("");
    };
    const escape = (e) => {
      if (e.key !== "Escape") return;
      setOpen("");
      opener.current?.focus();
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  const toggle = (name) => (e) => {
    opener.current = e.currentTarget;
    if (name === "plan" && open !== "plan") refreshUser();
    setOpen((now) => (now === name ? "" : name));
  };
  const button = (name) => ({ type: "button", "aria-expanded": open === name, "aria-haspopup": "dialog", onClick: toggle(name) });
  const signOut = () => {
    logout();
    navigate(isSuperAdmin ? "/admin/login" : "/login", { replace: true });
  };

  const name = user?.name || user?.email || "User";
  const links = isSuperAdmin
    ? [
        ["/admin/account", "My account", UserCog],
        ["/admin/settings", "Platform settings", Settings],
        ["/admin/logs", "System logs", ScrollText],
      ]
    : [
        ["/websites", "My websites", Globe],
        ["/billing", "Subscription & Credits", CreditCard],
        ["/settings", "Settings", Settings],
      ];

  return (
    <div className="topbar-user topmenu" ref={box}>
      {isSuperAdmin ? (
        <button {...button("plan")} className="topmenu-plan" aria-label="Super admin. Show platform numbers">
          <Shield size={14} aria-hidden="true" />
          <span>Super admin</span>
        </button>
      ) : (
        <button {...button("plan")} className="topmenu-plan" aria-label={`${subscription?.plan_name || "Basic"} plan, ${credits?.remaining ?? 0} credits. Show details`}>
          <Coins size={14} aria-hidden="true" />
          <span>{subscription?.plan_name || "Basic"}</span>
          <strong>{credits?.remaining ?? 0} cr</strong>
        </button>
      )}

      <button {...button("account")} className="topmenu-account" aria-label={`${name}. Show account details`}>
        <span className="avatar">{name.charAt(0).toUpperCase()}</span>
        <span className="user-email">{name}</span>
        <ChevronDown size={14} aria-hidden="true" />
      </button>

      <button {...button("signout")} className="icon-button" title="Sign out" aria-label="Sign out">
        <LogOut size={18} aria-hidden="true" />
      </button>

      {open && (
        <div className="topmenu-panel" role="dialog" aria-label={{ plan: isSuperAdmin ? "Platform numbers" : "Plan and credits", account: "Account", signout: "Sign out" }[open]}>
          {open === "plan" && (isSuperAdmin ? <PlatformPanel /> : <PlanPanel subscription={subscription} credits={credits} />)}

          {open === "account" && (
            <>
              <div className="topmenu-person">
                <span className="avatar">{name.charAt(0).toUpperCase()}</span>
                <div>
                  <strong>{name}</strong>
                  <small>{user?.email}</small>
                </div>
              </div>
              {user?.company && <Row label="Company">{user.company}</Row>}
              <Row label="Account type">{isSuperAdmin ? "Super admin" : "Customer"}</Row>
              <Row label="Member since">{day(user?.created_at)}</Row>
              <nav className="topmenu-links">
                {links.map(([to, label, Icon]) => (
                  <Link key={to} to={to} onClick={() => setOpen("")}>
                    <Icon size={15} aria-hidden="true" /> {label}
                  </Link>
                ))}
                <button type="button" onClick={signOut}>
                  <LogOut size={15} aria-hidden="true" /> Sign out
                </button>
              </nav>
            </>
          )}

          {open === "signout" && (
            <>
              <strong>Sign out of SEO Pilot?</strong>
              <p className="topmenu-note">{isSuperAdmin ? "All platform data stays saved." : "Your websites and reports stay saved."}</p>
              <div className="d-flex gap-2">
                <button type="button" className="btn btn-sm btn-outline-secondary flex-fill" onClick={() => setOpen("")}>
                  Stay
                </button>
                <button type="button" className="btn btn-sm btn-danger flex-fill" onClick={signOut}>
                  Sign out
                </button>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
