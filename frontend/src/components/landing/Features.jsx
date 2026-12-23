import {
  AlertTriangle,
  BarChart3,
  ChartPie,
  Clock3,
  FolderKanban,
  Globe,
  SearchCheck,
  Sparkles,
  Wrench,
} from "lucide-react";

const FEATURES = [
  {
    icon: BarChart3,
    tone: "",
    status: "live",
    statusLabel: "Available",
    title: "Website SEO Analysis",
    description:
      "Run on-demand SEO analyses that score your site from 0 to 100 with an easy-to-read grade and summary breakdown.",
    roadmap: null,
  },
  {
    icon: SearchCheck,
    tone: "sp-icon-box--emerald",
    status: "live",
    statusLabel: "Available",
    title: "Technical SEO Audit",
    description:
      "Inspect HTML structure, meta tags, heading hierarchy, image alt attributes, and internal/external link health automatically.",
    roadmap: null,
  },
  {
    icon: Globe,
    tone: "sp-icon-box--indigo",
    status: "live",
    statusLabel: "Available",
    title: "Website Crawler",
    description:
      "Crawl standard HTML and JavaScript-rendered pages with safe URL validation, timeouts, and configurable page limits.",
    roadmap: "Planned: Scheduled recurring crawls",
  },
  {
    icon: Sparkles,
    tone: "",
    status: "live",
    statusLabel: "Available",
    title: "AI-Powered Recommendations",
    description:
      "Generate prioritized, human-readable SEO action plans with reasoning, implementation steps, and code examples.",
    roadmap: null,
  },
  {
    icon: AlertTriangle,
    tone: "sp-icon-box--amber",
    status: "live",
    statusLabel: "Available",
    title: "SEO Issue Detection",
    description:
      "Identify critical, warning, and info-level problems while automatically grouping repeated shared-link findings across pages.",
    roadmap: null,
  },
  {
    icon: Wrench,
    tone: "sp-icon-box--emerald",
    status: "live",
    statusLabel: "Available",
    title: "Automated SEO Fix Suggestions",
    description:
      "Generate reviewable before/after markup corrections with explicit user approval—never altering live pages unapproved.",
    roadmap: "Planned: One-click CMS publishing connectors",
  },
  {
    icon: Clock3,
    tone: "sp-icon-box--indigo",
    status: "live",
    statusLabel: "Available",
    title: "SEO Report History",
    description:
      "Access past crawl reports stored in your workspace to monitor score changes, issue counts, and audit timestamps.",
    roadmap: "Planned: Exportable PDF & CSV reports",
  },
  {
    icon: FolderKanban,
    tone: "",
    status: "live",
    statusLabel: "Available",
    title: "Website Management",
    description:
      "Add, organize, and manage multiple websites from a single clean dashboard with isolated per-site reports and fixes.",
    roadmap: "Planned: Multi-user team workspaces",
  },
  {
    icon: ChartPie,
    tone: "sp-icon-box--emerald",
    status: "live",
    statusLabel: "Available",
    title: "Insights Studio",
    description:
      "Connect files, Google Sheets, databases, web APIs and your SEO audits, then build interactive dashboards to share, export or email.",
    roadmap: null,
  },
];

export default function Features() {
  return (
    <section id="features" className="sp-section">
      <div className="sp-container">
        <div className="sp-section-header">
          <span className="sp-eyebrow">Platform Capabilities</span>
          <h2>Everything You Need to Improve Your SEO</h2>
          <p>
            Every module in SEOPilot works together—from crawling your live
            pages to prioritizing fixes—with clear visibility into what is live
            today and what is planned next.
          </p>
        </div>

        <div className="sp-features-legend">
          <span className="sp-status-pill sp-status-pill--live">
            Available in SEOPilot v1.0
          </span>
          <span className="sp-status-pill sp-status-pill--planned">
            Planned Roadmap Enhancements Noted Below
          </span>
        </div>

        <div className="sp-features-grid">
          {FEATURES.map(
            ({ icon: Icon, tone, statusLabel, title, description, roadmap }) => (
              <article className="sp-feature-card" key={title}>
                <div className="sp-feature-head">
                  <div className={`sp-icon-box ${tone}`}>
                    <Icon size={21} />
                  </div>
                  <span className="sp-status-pill sp-status-pill--live">
                    {statusLabel}
                  </span>
                </div>

                <h3>{title}</h3>
                <p>{description}</p>

                {roadmap && (
                  <div className="sp-feature-roadmap">
                    <span className="sp-status-pill sp-status-pill--planned">
                      Planned
                    </span>
                    <span>{roadmap.replace("Planned: ", "")}</span>
                  </div>
                )}
              </article>
            )
          )}
        </div>
      </div>
    </section>
  );
}
