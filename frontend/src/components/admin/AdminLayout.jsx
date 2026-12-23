import { Shield } from "lucide-react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import TopbarMenus from "../TopbarMenus";
import { ADMIN_MENU, findAdminSection } from "./adminMenu";

/** Shell for the super admin portal: separate from the customer AppLayout. */
export default function AdminLayout() {
  const location = useLocation();

  const parts = location.pathname.split("/"); // ["", "admin", "<section>", ...]
  let title = findAdminSection(parts[2])?.title;
  if (parts[2] === "users") title = "Customer details";
  if (parts[2] === "websites" && parts[3]) title = "Website details";
  const onModulesPage = parts[2] === "websites" && parts[4] === "modules";
  if (onModulesPage) title = "Audit & fix modules";

  return (
    <div className="app-shell admin-shell">
      <aside className="sidebar admin-sidebar">
        <div className="brand">
          <span className="brand-mark admin-brand-mark">
            <Shield size={20} />
          </span>
          <span>
            SEO<span className="brand-accent">Pilot</span>
            <small className="admin-brand-tag">ADMIN</small>
          </span>
        </div>

        <nav aria-label="Admin sections">
          {ADMIN_MENU.map((group) => (
            <div key={group.group} className="admin-nav-group">
              <div className="sidebar-label">{group.group.toUpperCase()}</div>
              {group.items.map(({ id, label, icon: Icon }) => (
                <NavLink
                  key={id}
                  to={`/admin/${id}`}
                  className={({ isActive }) => {
                    // Detail pages keep their parent section highlighted
                    const parentActive =
                      (id === "customers" && parts[2] === "users") ||
                      (id === "websites" && parts[2] === "websites" && !onModulesPage) ||
                      (id === "modules" && onModulesPage);
                    return `nav-link ${isActive || parentActive ? "active" : ""}`;
                  }}
                >
                  <Icon size={18} />
                  {label}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>

        <div className="sidebar-bottom">
          <span className="version">SEO Pilot Admin · v2.0</span>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div className="topbar-title">
            <div>
              <h5>{title || "Super Admin"}</h5>
              <small>Super admin console</small>
            </div>
          </div>
          <TopbarMenus />
        </header>
        <main className="page-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
