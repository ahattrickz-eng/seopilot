import {
  Activity,
  ChartPie,
  CreditCard,
  Globe,
  KeyRound,
  Layers,
  LayoutDashboard,
  SearchCheck,
  Settings,
} from "lucide-react";

import { NavLink } from "react-router-dom";
import { useAuth } from "../hooks/useAuth";

const links = [
  ["/dashboard", "Dashboard", LayoutDashboard],
  ["/websites", "My websites", Globe],
  ["/modules", "SEO & GEO modules", Layers],
  ["/insights", "Insights Studio", ChartPie],
  ["/billing", "Subscription & Credits", CreditCard],
  ["/api-keys", "API Keys & WordPress", KeyRound],
  ["/settings", "Settings", Settings],
];

export default function Sidebar() {
  const { isSuperAdmin, subscription, credits } = useAuth();

  return (
    <aside className="sidebar">
      <div className="brand">
        <span className="brand-mark">
          <SearchCheck size={21} />
        </span>
        <span>SEO<span className="brand-accent">Pilot</span></span>
      </div>

      <div className="sidebar-label">WORKSPACE</div>

      <nav>
        {links.map(([to, label, Icon]) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) =>
              `nav-link ${isActive ? "active" : ""}`
            }
          >
            <Icon size={18} />
            {label}
          </NavLink>
        ))}
      </nav>

      <div className="sidebar-bottom">
        {!isSuperAdmin && (
          <div className="sidebar-tip">
            <Activity size={18} />
            <strong>
              {subscription?.plan_name || "Basic"} Plan
            </strong>
            <p>
              AI Credits remaining: <strong>{credits?.remaining ?? 0}</strong>
            </p>
          </div>
        )}
        <span className="version">SEO Pilot · v2.0</span>
      </div>
    </aside>
  );
}
