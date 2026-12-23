import { useState } from "react";
import { Link } from "react-router-dom";
import { SearchCheck, X } from "lucide-react";

const MODAL_CONTENT = {
  contact: {
    title: "Contact SEOPilot",
    paragraphs: [
      "Have questions about running SEO audits, connecting your website, or providing product feedback?",
      "You can access the live workspace directly via Sign In or create a new account to test SEOPilot with your own websites.",
      "For project inquiries or technical support, reach out to the SEOPilot development team via your workspace documentation.",
    ],
  },
  privacy: {
    title: "Privacy Policy (Overview)",
    paragraphs: [
      "SEOPilot stores only the account details, connected website URLs, crawl reports, and proposed fix records required to operate your SEO workspace.",
      "Your website analysis reports and proposed fixes are scoped strictly to your authenticated user account.",
      "SEOPilot never publishes automated changes to a live website without explicit user authorization and approval.",
    ],
  },
  terms: {
    title: "Terms and Conditions (Overview)",
    paragraphs: [
      "By using SEOPilot, you agree to run crawls only on websites you own or are authorized to inspect.",
      "AI-generated recommendations and automated fix suggestions are advisory tools and should always be reviewed against your actual website content before deployment.",
      "Pricing tiers displayed on this landing page are illustrative sample plans; no billing or payment processing is active on this site.",
    ],
  },
};

export default function Footer() {
  const [modalKey, setModalKey] = useState(null);
  const activeModal = modalKey ? MODAL_CONTENT[modalKey] : null;

  return (
    <>
      <footer className="sp-footer">
        <div className="sp-container">
          <div className="sp-footer-grid">
            <div>
              <a href="#home" className="sp-brand">
                <span className="sp-brand-icon" aria-hidden="true">
                  <SearchCheck size={19} strokeWidth={2.3} />
                </span>
                <span>
                  SEO<span className="sp-brand-accent">Pilot</span>
                </span>
              </a>
              <p className="sp-footer-about">
                AI-powered SEO analysis and automation platform helping teams
                crawl websites, diagnose technical issues, and generate
                actionable recommendations with confidence.
              </p>
            </div>

            <div className="sp-footer-col">
              <h4>Product</h4>
              <ul>
                <li>
                  <a href="#features">Features</a>
                </li>
                <li>
                  <a href="#how-it-works">How It Works</a>
                </li>
                <li>
                  <a href="#product-preview">Dashboard Preview</a>
                </li>
                <li>
                  <a href="#pricing">Pricing</a>
                </li>
                <li>
                  <a href="#faq">FAQ</a>
                </li>
              </ul>
            </div>

            <div className="sp-footer-col">
              <h4>Company</h4>
              <ul>
                <li>
                  <a href="#about">About</a>
                </li>
                <li>
                  <button
                    type="button"
                    className="sp-footer-link-btn"
                    onClick={() => setModalKey("contact")}
                  >
                    Contact
                  </button>
                </li>
                <li>
                  <Link to="/login">Sign In</Link>
                </li>
                <li>
                  <Link to="/register">Get Started</Link>
                </li>
              </ul>
            </div>

            <div className="sp-footer-col">
              <h4>Legal</h4>
              <ul>
                <li>
                  <button
                    type="button"
                    className="sp-footer-link-btn"
                    onClick={() => setModalKey("privacy")}
                  >
                    Privacy Policy
                  </button>
                </li>
                <li>
                  <button
                    type="button"
                    className="sp-footer-link-btn"
                    onClick={() => setModalKey("terms")}
                  >
                    Terms and Conditions
                  </button>
                </li>
              </ul>
            </div>
          </div>

          <div className="sp-footer-bottom">
            <span>
              © {new Date().getFullYear()} SEOPilot. All rights reserved.
            </span>
            <span>AI-Powered SEO Analysis &amp; Automation Platform</span>
          </div>
        </div>
      </footer>

      {activeModal && (
        <div
          className="sp-modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="sp-modal-title"
          onClick={() => setModalKey(null)}
        >
          <div className="sp-modal" onClick={(e) => e.stopPropagation()}>
            <div className="sp-modal-head">
              <h3 id="sp-modal-title">{activeModal.title}</h3>
              <button
                type="button"
                className="sp-modal-close"
                aria-label="Close modal"
                onClick={() => setModalKey(null)}
              >
                <X size={18} />
              </button>
            </div>
            {activeModal.paragraphs.map((text) => (
              <p key={text}>{text}</p>
            ))}
          </div>
        </div>
      )}
    </>
  );
}
