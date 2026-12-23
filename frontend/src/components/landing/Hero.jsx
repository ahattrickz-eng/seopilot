import { Link } from "react-router-dom";
import {
  Activity,
  ArrowRight,
  CheckCircle2,
  Globe,
  Lock,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import { useAuth } from "../../hooks/useAuth";

const KEYWORD_BARS = [
  { label: "W1", height: "42%" },
  { label: "W2", height: "54%" },
  { label: "W3", height: "58%" },
  { label: "W4", height: "72%" },
  { label: "W5", height: "80%" },
  { label: "W6", height: "94%", peak: true },
];

export default function Hero() {
  const { isAuthenticated } = useAuth();
  const score = 89;
  const radius = 32;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference - (score / 100) * circumference;

  return (
    <section id="home" className="sp-hero">
      <div className="sp-container sp-hero-grid">
        {/* Left Copy */}
        <div>
          <div className="sp-hero-badge">
            <span className="sp-hero-badge-pill">AI SEO</span>
            <span>Automated Technical Audits &amp; AI Optimization</span>
          </div>

          <h1>
            Your Website Deserves to{" "}
            <span className="sp-gradient-text">Rank Higher.</span>
          </h1>

          <p className="sp-hero-lead">
            Discover technical SEO issues, analyze your website performance, and
            generate AI-powered recommendations with one intelligent SEO
            platform.
          </p>

          <div className="sp-hero-actions">
            <Link
              to={isAuthenticated ? "/websites" : "/register"}
              className="sp-btn sp-btn--primary sp-btn--lg"
            >
              Start Free SEO Analysis <ArrowRight size={17} />
            </Link>
            <a
              href="#features"
              className="sp-btn sp-btn--secondary sp-btn--lg"
            >
              Explore Features
            </a>
          </div>

          <div className="sp-hero-highlights">
            <span>
              <CheckCircle2 size={15} /> Automated Website Crawling
            </span>
            <span>
              <CheckCircle2 size={15} /> AI-Powered Action Plans
            </span>
            <span>
              <CheckCircle2 size={15} /> Approval-First Fix Suggestions
            </span>
          </div>
        </div>

        {/* Right Product Dashboard Illustration */}
        <div
          className="sp-hero-visual"
          aria-label="SEOPilot product dashboard illustration"
        >
          <div className="sp-hero-glow" aria-hidden="true" />

          <div className="sp-hero-card">
            <div className="sp-window-bar">
              <div className="sp-window-dots" aria-hidden="true">
                <span />
                <span />
                <span />
              </div>
              <div className="sp-window-url">
                <Lock size={11} /> seopilot / analysis / overview
              </div>
              <span className="sp-window-tag">Demo Preview</span>
            </div>

            <div className="sp-hero-mockup-body">
              {/* Website Analysis Overview */}
              <div className="sp-mock-overview-bar">
                <div className="sp-mock-site">
                  <div className="sp-mock-site-icon">
                    <Globe size={16} />
                  </div>
                  <div>
                    <strong>demo-storefront.example</strong>
                    <span>24 pages crawled · Technical &amp; On-Page Audit</span>
                  </div>
                </div>
                <span className="sp-status-pill sp-status-pill--live">
                  Analyzed
                </span>
              </div>

              {/* SEO Score & Website Health */}
              <div className="sp-mock-top-grid">
                <div className="sp-mock-panel">
                  <div className="sp-mock-panel-label">
                    <span>SEO Score</span>
                    <TrendingUp size={13} color="#2563EB" />
                  </div>
                  <div className="sp-score-ring-row">
                    <svg className="sp-ring-svg" viewBox="0 0 80 80">
                      <circle
                        cx="40"
                        cy="40"
                        r={radius}
                        fill="none"
                        stroke="#E8EFFA"
                        strokeWidth="7"
                      />
                      <circle
                        cx="40"
                        cy="40"
                        r={radius}
                        fill="none"
                        stroke="#2563EB"
                        strokeWidth="7"
                        strokeLinecap="round"
                        strokeDasharray={circumference}
                        strokeDashoffset={dashOffset}
                        transform="rotate(-90 40 40)"
                      />
                      <text
                        x="40"
                        y="44"
                        textAnchor="middle"
                        fontSize="18"
                        fontWeight="800"
                        fill="#0A1628"
                        fontFamily="Plus Jakarta Sans, sans-serif"
                      >
                        {score}
                      </text>
                    </svg>
                    <div className="sp-score-meta">
                      <strong>Grade A-</strong>
                      <span>Strong SEO Health</span>
                    </div>
                  </div>
                </div>

                <div className="sp-mock-panel">
                  <div className="sp-mock-panel-label">
                    <span>Website Health</span>
                    <Activity size={13} color="#059669" />
                  </div>
                  <div className="sp-health-value">
                    94% <small>Demo metric</small>
                  </div>
                  <div className="sp-health-bar">
                    <div className="sp-health-fill" style={{ width: "94%" }} />
                  </div>
                  <div className="sp-health-sub">
                    <span>Crawlable: 24/24</span>
                    <span>Links checked: 186</span>
                  </div>
                </div>
              </div>

              {/* SEO Issues & Keyword Performance */}
              <div className="sp-mock-mid-grid">
                <div className="sp-mock-panel">
                  <div className="sp-mock-panel-label">
                    <span>SEO Issues</span>
                    <span>14 total</span>
                  </div>
                  <div className="sp-issues-mini">
                    <div className="sp-issue-chip">
                      <span>
                        <i className="sp-dot sp-dot--rose" /> Critical
                      </span>
                      <strong>2</strong>
                    </div>
                    <div className="sp-issue-chip">
                      <span>
                        <i className="sp-dot sp-dot--amber" /> Medium
                      </span>
                      <strong>5</strong>
                    </div>
                    <div className="sp-issue-chip">
                      <span>
                        <i className="sp-dot sp-dot--blue" /> Low
                      </span>
                      <strong>7</strong>
                    </div>
                  </div>
                </div>

                <div className="sp-mock-panel">
                  <div className="sp-mock-panel-label">
                    <span>Keyword Visibility</span>
                    <span style={{ color: "#059669" }}>Sample Trend</span>
                  </div>
                  <div className="sp-kw-bars">
                    {KEYWORD_BARS.map((bar) => (
                      <div className="sp-kw-bar-col" key={bar.label}>
                        <div
                          className={`sp-kw-bar ${
                            bar.peak ? "sp-kw-bar--peak" : ""
                          }`}
                          style={{ height: bar.height }}
                        />
                        <span>{bar.label}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>

              {/* AI Recommendations Card */}
              <div className="sp-mock-ai-card">
                <div className="sp-mock-ai-icon">
                  <Sparkles size={17} />
                </div>
                <div>
                  <strong>
                    AI Recommendation
                    <span className="sp-window-tag">High Priority</span>
                  </strong>
                  <p>
                    Add unique meta descriptions to 2 high-traffic product pages
                    and descriptive anchor text to 4 shared navigation links.
                  </p>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
