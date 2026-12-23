import { Link } from "react-router-dom";
import {
  AlertTriangle,
  BarChart3,
  Check,
  KeyRound,
  Lock,
  MailCheck,
  Search,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  User,
  Zap,
} from "lucide-react";
import "../styles/auth.css";
import "../styles/auth-float.css";

const CHECKS = [
  { label: "Meta titles & descriptions", value: "48 pages" },
  { label: "Core Web Vitals", value: "Passed" },
  { label: "Broken links", value: "2 found", warn: true },
  { label: "Structured data", value: "Valid" },
];

// Floating icon bubbles. `step` lights up the bubble for the current register step.
const BUBBLES = [
  { icon: User, cls: "p1", step: 0 },
  { icon: MailCheck, cls: "p2", step: 1 },
  { icon: KeyRound, cls: "p3", step: 2 },
  { icon: Check, cls: "p4", step: 3 },
  { icon: Search, cls: "p5" },
  { icon: BarChart3, cls: "p6" },
];

/** step: undefined on Login; 0-3 on Register (highlights that bubble). */
export default function AuthLayout({ children, heading, lead, step }) {
  return (
    <div className="ax-page">
      <aside className="ax-art" aria-hidden="true">
        <span className="ax-blob b1" />
        <span className="ax-blob b2" />
        <span className="ax-blob b3" />
        <span className="ax-dots" />

        <Link to="/" className="ax-brand" tabIndex={-1}>
          <span className="ax-brand-mark">✦</span> SEO Pilot
        </Link>

        <div className="ax-art-body">
          <div className="ax-art-eyebrow">SMARTER WEBSITE GROWTH</div>
          <h1>
            {heading || (
              <>
                Make your website
                <br />
                <span>search-ready.</span>
              </>
            )}
          </h1>
          <p className="ax-art-lead">
            {lead || "Find technical issues, track your SEO score and fix problems faster with AI-powered insights."}
          </p>

          <div className="ax-float-stage">
            {BUBBLES.map(({ icon: Icon, cls, step: s }) => (
              <span
                key={cls}
                className={`ax-bubble ${cls} ${typeof s === "number" && s === step ? "on" : ""}`}
              >
                <Icon size={cls === "p5" || cls === "p6" ? 16 : 20} />
              </span>
            ))}

            <div className="ax-card">
              <div className="ax-card-top">
                <div className="ax-ring">
                  <svg width="74" height="74" viewBox="0 0 74 74">
                    <defs>
                      <linearGradient id="axRingGrad" x1="0" y1="0" x2="1" y2="1">
                        <stop offset="0%" stopColor="#a5a3ff" />
                        <stop offset="100%" stopColor="#34d399" />
                      </linearGradient>
                    </defs>
                    <circle className="track" cx="37" cy="37" r="32" fill="none" strokeWidth="7" />
                    <circle className="bar" cx="37" cy="37" r="32" fill="none" strokeWidth="7" />
                  </svg>
                  <strong>92</strong>
                </div>
                <div>
                  <div className="ax-card-title">SEO Health Score</div>
                  <div className="ax-card-sub">yourwebsite.com · 48 pages</div>
                  <div className="ax-live"><i /> Live audit</div>
                </div>
              </div>
              <ul className="ax-checks">
                {CHECKS.map((c) => (
                  <li key={c.label}>
                    <span className={`ax-check-icon ${c.warn ? "warn" : ""}`}>
                      {c.warn ? <AlertTriangle size={11} /> : <Check size={12} strokeWidth={3} />}
                    </span>
                    {c.label}
                    <em>{c.value}</em>
                  </li>
                ))}
              </ul>
            </div>

            <div className="ax-chip c1"><TrendingUp size={15} /> +38% organic traffic</div>
            <div className="ax-chip c2"><Sparkles size={15} /> AI fix ready</div>
          </div>
        </div>

        <div className="ax-art-foot">
          <span><Zap size={13} /> Fast site crawling</span>
          <span><ShieldCheck size={13} /> Secure by design</span>
          <span><Lock size={13} /> Private data</span>
        </div>
      </aside>

      <main className="ax-side">
        <div className="ax-panel">
          <Link to="/" className="ax-mobile-brand">
            <span className="ax-brand-mark" style={{ color: "#fff" }}>✦</span> SEO Pilot
          </Link>
          {children}
        </div>
      </main>
    </div>
  );
}
