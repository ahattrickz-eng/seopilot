import { Check, Minus, Sparkles } from "lucide-react";

const BENEFITS = [
  {
    title: "Save time with automated website crawling",
    detail:
      "Replace repetitive manual page checks with a fast crawler that inspects pages and links automatically.",
  },
  {
    title: "Find SEO problems faster",
    detail:
      "Spot missing meta tags, broken heading hierarchy, and image alt gaps immediately after every scan.",
  },
  {
    title: "Understand issues with simple explanations",
    detail:
      "Every finding is paired with clear severity labels and plain-English guidance—no cryptic jargon.",
  },
  {
    title: "Generate practical AI recommendations",
    detail:
      "Turn raw crawl findings into step-by-step action plans with ready-to-review code examples.",
  },
  {
    title: "Track SEO reports over time",
    detail:
      "Store every audit in your history so you can compare SEO scores and verify improvements.",
  },
  {
    title: "Manage multiple websites",
    detail:
      "Monitor personal projects, client domains, or marketing microsites from one organized workspace.",
  },
];

export default function Benefits() {
  return (
    <section id="about" className="sp-section sp-section--subtle">
      <div className="sp-container sp-benefits-grid">
        <div className="sp-benefits-copy">
          <span className="sp-eyebrow">Why SEOPilot</span>
          <h2>Make SEO Optimization Simpler and Smarter</h2>
          <p>
            SEOPilot was built to bridge the gap between complex enterprise SEO
            crawlers and manual checklists—giving teams clarity, speed, and
            human-approved automation in one platform.
          </p>

          <div className="sp-benefit-items">
            {BENEFITS.map((item) => (
              <div className="sp-benefit-item" key={item.title}>
                <span className="sp-benefit-check" aria-hidden="true">
                  <Check size={14} strokeWidth={2.8} />
                </span>
                <div>
                  <strong>{item.title}</strong>
                  <span>{item.detail}</span>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="sp-compare-card">
          <h3>From Manual Spreadsheets to Intelligent Automation</h3>
          <p>
            See how SEOPilot simplifies day-to-day technical SEO workflows.
          </p>

          <div className="sp-compare-col-stack">
            <div className="sp-compare-box sp-compare-box--manual">
              <h4>Traditional Manual Audits</h4>
              <ul>
                <li>
                  <Minus size={15} color="#94A3B8" /> Hours spent inspecting
                  HTML tags page by page
                </li>
                <li>
                  <Minus size={15} color="#94A3B8" /> Long CSV exports without
                  clear fix priorities
                </li>
                <li>
                  <Minus size={15} color="#94A3B8" /> Repeated warnings cluttering
                  every report
                </li>
                <li>
                  <Minus size={15} color="#94A3B8" /> Disconnected notes across
                  multiple websites
                </li>
              </ul>
            </div>

            <div className="sp-compare-box sp-compare-box--pilot">
              <h4>
                <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                  <Sparkles size={14} /> With SEOPilot
                </span>
              </h4>
              <ul>
                <li>
                  <Check size={15} color="#38BDF8" /> Automated multi-page
                  crawling &amp; 0–100 scoring
                </li>
                <li>
                  <Check size={15} color="#38BDF8" /> Grouped issues ranked by
                  severity &amp; root cause
                </li>
                <li>
                  <Check size={15} color="#38BDF8" /> AI-generated action plans
                  with markup examples
                </li>
                <li>
                  <Check size={15} color="#38BDF8" /> Approval-first fix review
                  &amp; centralized report history
                </li>
              </ul>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
