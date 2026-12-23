import {
  Activity,
  Bot,
  Info,
  Radar,
  ShieldCheck,
} from "lucide-react";

const PILLARS = [
  {
    icon: Radar,
    tone: "",
    metric: "10+ Checks",
    title: "Automated SEO Audits",
    description:
      "Crawl pages automatically and evaluate metadata, headings, content, images, and link signals in one pass.",
  },
  {
    icon: ShieldCheck,
    tone: "sp-icon-box--indigo",
    metric: "6 Analyzers",
    title: "Technical SEO Monitoring",
    description:
      "Detect missing titles, broken hierarchy, empty anchors, and structural bottlenecks across every scanned URL.",
  },
  {
    icon: Bot,
    tone: "sp-icon-box--emerald",
    metric: "AI Guided",
    title: "AI-Powered Recommendations",
    description:
      "Convert raw audit issues into prioritized, plain-English improvement plans tailored to your actual site data.",
  },
  {
    icon: Activity,
    tone: "sp-icon-box--amber",
    metric: "0–100 Score",
    title: "Website Health Tracking",
    description:
      "Benchmark your overall SEO grade and review stored report history to track site health over time.",
  },
];

export default function TrustedBy() {
  return (
    <section className="sp-trust" aria-label="Platform capabilities overview">
      <div className="sp-container">
        <div className="sp-trust-header">
          <p>
            Purpose-built SEO intelligence for founders, developers, and growing
            teams
          </p>
          <span className="sp-demo-tag">
            <Info size={13} /> Illustrative demo values &amp; platform capabilities
          </span>
        </div>

        <div className="sp-trust-grid">
          {PILLARS.map(({ icon: Icon, tone, metric, title, description }) => (
            <div className="sp-trust-card" key={title}>
              <div className="sp-trust-top">
                <div className={`sp-icon-box ${tone}`}>
                  <Icon size={20} />
                </div>
                <span className="sp-trust-metric">{metric}</span>
              </div>
              <h3>{title}</h3>
              <p>{description}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
