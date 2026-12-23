import { useState } from "react";
import { ChevronDown } from "lucide-react";

const FAQ_ITEMS = [
  {
    q: "What is SEOPilot?",
    a: "SEOPilot is an AI-powered SEO analysis and automation platform that crawls your websites, calculates a 0–100 SEO score, highlights technical and on-page issues, generates AI recommendations, and proposes reviewable SEO fixes from a single workspace.",
  },
  {
    q: "How does SEO analysis work?",
    a: "When you start an analysis for a connected website, SEOPilot's crawler fetches your pages and runs dedicated analyzers for HTML metadata, headings, content quality, images, and internal/external links. The findings are scored and stored as a structured SEO report.",
  },
  {
    q: "What is an SEO audit?",
    a: "An SEO audit is a systematic inspection of a website's technical foundation and on-page elements—such as title tags, meta descriptions, heading structure, alt text, and link anchor quality—to uncover issues that can limit search engine indexing and rankings.",
  },
  {
    q: "How does AI generate recommendations?",
    a: "After your crawl completes, SEOPilot sends the detected audit issues and page context to its AI recommendation engine, which returns a prioritized list of practical improvements complete with why each issue matters, implementation steps, and example markup.",
  },
  {
    q: "Can I analyze multiple websites?",
    a: "Yes. You can add and manage multiple websites inside your SEOPilot workspace. Each website keeps its own audit reports, detected issues, AI recommendations, and proposed fixes.",
  },
  {
    q: "Is SEOPilot beginner-friendly?",
    a: "Yes. Rather than overwhelming you with raw crawl logs, SEOPilot organizes findings into a clear 0–100 score, letter grade, severity-labelled issues, and plain-English AI guidance—making it approachable for both beginners and technical teams.",
  },
  {
    q: "How can I access my SEO reports?",
    a: "Sign in to your SEOPilot dashboard and open any connected website to view its latest audit report, or click History next to a website on the My websites page to review all previously completed reports.",
  },
];

export default function FAQ() {
  const [openIndex, setOpenIndex] = useState(0);

  return (
    <section id="faq" className="sp-section">
      <div className="sp-container">
        <div className="sp-section-header">
          <span className="sp-eyebrow">FAQ</span>
          <h2>Frequently Asked Questions</h2>
          <p>
            Everything you need to know about how SEOPilot crawls websites,
            generates AI recommendations, and organizes your reports.
          </p>
        </div>

        <div className="sp-faq-list">
          {FAQ_ITEMS.map((item, idx) => {
            const isOpen = openIndex === idx;
            return (
              <div
                key={item.q}
                className={`sp-faq-item ${isOpen ? "sp-faq-item--open" : ""}`}
              >
                <button
                  type="button"
                  className="sp-faq-trigger"
                  aria-expanded={isOpen}
                  aria-controls={`faq-panel-${idx}`}
                  id={`faq-trigger-${idx}`}
                  onClick={() => setOpenIndex(isOpen ? -1 : idx)}
                >
                  <span>{item.q}</span>
                  <ChevronDown size={19} />
                </button>
                {isOpen && (
                  <p
                    id={`faq-panel-${idx}`}
                    role="region"
                    aria-labelledby={`faq-trigger-${idx}`}
                    className="sp-faq-body"
                  >
                    {item.a}
                  </p>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
