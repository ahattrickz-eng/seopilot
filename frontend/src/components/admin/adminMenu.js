import {
  BarChart3,
  Building2,
  CalendarClock,
  Coins,
  FileBarChart,
  Gift,
  Globe,
  KeyRound,
  Layers,
  Link2,
  LineChart,
  Plug,
  ReceiptText,
  ScrollText,
  UserCog,
  Users,
} from "lucide-react";

/** Super admin portal navigation. Each item's id is its URL: /admin/<id>. */
export const ADMIN_MENU = [
  {
    group: "Insights",
    items: [
      { id: "overview", label: "Overview", icon: BarChart3, title: "Platform overview" },
      { id: "analytics", label: "Analytics", icon: LineChart, title: "Analytics" },
      { id: "reports", label: "Reports", icon: FileBarChart, title: "Reports centre" },
    ],
  },
  {
    group: "Customers",
    items: [
      { id: "customers", label: "Customers", icon: Users, title: "Customers" },
      { id: "companies", label: "Companies", icon: Building2, title: "Companies" },
      { id: "shares", label: "Share Links", icon: Link2, title: "Share links" },
    ],
  },
  {
    group: "Optimization",
    items: [
      { id: "modules", label: "SEO & GEO Modules", icon: Layers, title: "SEO & GEO modules" },
    ],
  },
  {
    group: "Billing & credits",
    items: [
      { id: "subscriptions", label: "Subscriptions", icon: CalendarClock, title: "Subscriptions" },
      { id: "payments", label: "Payments", icon: ReceiptText, title: "Payments" },
      { id: "allotment", label: "Credit Allotment", icon: Gift, title: "Credit allotment" },
      { id: "credits", label: "Credit Monitoring", icon: Coins, title: "Credit monitoring" },
    ],
  },
  {
    group: "Platform",
    items: [
      { id: "websites", label: "Websites", icon: Globe, title: "Websites" },
      { id: "wordpress", label: "WordPress", icon: Plug, title: "WordPress connections" },
      { id: "logs", label: "System Logs", icon: ScrollText, title: "System logs" },
      { id: "settings", label: "Settings", icon: KeyRound, title: "Platform settings" },
      { id: "account", label: "My Account", icon: UserCog, title: "My account" },
    ],
  },
];

export const ADMIN_SECTIONS = ADMIN_MENU.flatMap((g) => g.items);

export function findAdminSection(id) {
  return ADMIN_SECTIONS.find((s) => s.id === id);
}
