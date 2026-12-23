import {
  FileWarning,
  Globe,
  Radar,
  Sparkles,
} from "lucide-react";

const STEPS = [
  {
    number: "01",
    icon: Globe,
    title: "Add Your Website",
    description:
      "Enter your website URL and an optional display name to register your domain inside your SEOPilot workspace.",
  },
  {
    number: "02",
    icon: Radar,
    title: "Crawl and Analyze",
    description:
      "Launch an automated crawl that scans your pages, extracts HTML signals, and evaluates technical, content, link, and image SEO.",
  },
  {
    number: "03",
    icon: FileWarning,
    title: "Identify SEO Issues",
    description:
      "Review your 0–100 SEO score, website health overview, and severity-ranked findings with repeated issues automatically grouped.",
  },
  {
    number: "04",
    icon: Sparkles,
    title: "Get AI-Powered Recommendations",
    description:
      "Generate actionable AI improvement steps and review proposed before/after SEO fixes with full human approval control.",
  },
];

export default function HowItWorks() {
  return (
    <section id="how-it-works" className="sp-section sp-section--subtle">
      <div className="sp-container">
        <div className="sp-section-header">
          <span className="sp-eyebrow">Simple 4-Step Workflow</span>
          <h2>How SEOPilot Works</h2>
          <p>
            Go from an unaudited website to prioritized, AI-assisted SEO
            improvements in four clear steps—no steep learning curve required.
          </p>
        </div>

        <div className="sp-steps-track">
          {STEPS.map(({ number, icon: Icon, title, description }) => (
            <div className="sp-step-card" key={number}>
              <div className="sp-step-top">
                <span className="sp-step-number">{number}</span>
                <span className="sp-step-icon" aria-hidden="true">
                  <Icon size={19} />
                </span>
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
