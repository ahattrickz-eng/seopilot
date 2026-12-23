import { Menu } from "lucide-react";
import { useLocation } from "react-router-dom";

import TopbarMenus from "./TopbarMenus";

const titles = {
  dashboard: "Dashboard",
  websites: "My websites",
  insights: "Insights Studio",
  history: "Analysis history",
  billing: "Subscription & Credits",
  "api-keys": "API Keys & WordPress",
  settings: "Settings",
  analysis: "Website analysis",
  report: "SEO report",
  issues: "SEO issues",
  recommendations: "AI recommendations",
  fixes: "Ready-made code fixes",
  "ai-solver": "AI issue solver",
  modules: "SEO & GEO modules",
};

export default function Navbar() {
  const segment = useLocation().pathname.split("/")[1];

  return (
    <header className="topbar">
      <div className="topbar-title">
        <span className="mobile-brand">
          <Menu size={19} />
        </span>
        <div>
          <h5>{titles[segment] || "SEO Pilot"}</h5>
          <small>Monitor, analyse and improve your website SEO</small>
        </div>
      </div>
      <TopbarMenus />
    </header>
  );
}