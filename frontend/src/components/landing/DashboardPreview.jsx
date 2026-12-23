import { useState } from "react";
import {
  AlertTriangle,
  FileWarning,
  Info,
  LayoutDashboard,
  Lock,
  SearchCheck,
  Sparkles,
} from "lucide-react";

const SAMPLE_SITES = {
  "acmesaas.example": {
    domain: "https://acmesaas.example",
    score: 88,
    grade: "Grade B+",
    health: "91%",
    pagesScanned: 24,
    totalIssues: 24,
    critical: 3,
    medium: 9,
    low: 12,
    trendPoints: [64, 71, 75, 81, 84, 88],
    auditRows: [
      {
        issue: "Missing meta description",
        page: "/pricing",
        severity: "critical",
        category: "Metadata",
        status: "Fix suggested",
      },
      {
        issue: "Duplicate H1 heading tag",
        page: "/features",
        severity: "critical",
        category: "Structure",
        status: "Fix suggested",
      },
      {
        issue: "Links have empty anchor text (4 pages)",
        page: "/ (shared nav)",
        severity: "medium",
        category: "Links",
        status: "Grouped issue",
      },
      {
        issue: "Images missing descriptive alt text",
        page: "/case-studies",
        severity: "medium",
        category: "Images",
        status: "Fix suggested",
      },
      {
        issue: "Title tag slightly exceeds 60 characters",
        page: "/blog/seo-guide",
        severity: "low",
        category: "Metadata",
        status: "Advisory",
      },
    ],
    recommendations: [
      {
        title: "Write unique, intent-focused meta descriptions for key conversion pages",
        priority: "High",
        reason:
          "Pages without meta descriptions rely on auto-generated search snippets, often lowering organic click-through rate.",
        code: `<meta name="description" content="Compare transparent plans and start automating technical SEO audits with AcmeSaaS." />`,
      },
      {
        title: "Consolidate to a single H1 tag on /features",
        priority: "High",
        reason:
          "Multiple H1 elements dilute primary topic hierarchy for crawlers and screen readers.",
        code: `<h1>Platform Features</h1>\n<!-- Demote secondary hero headings to <h2> -->`,
      },
      {
        title: "Add accessible anchor text to shared header icon links",
        priority: "Medium",
        reason:
          "Fixing the shared navigation component once resolves the empty-anchor warning across 4 crawled pages.",
        code: `<a href="/search" aria-label="Search documentation">Search</a>`,
      },
    ],
  },
  "northstar-docs.example": {
    domain: "https://northstar-docs.example",
    score: 93,
    grade: "Grade A",
    health: "96%",
    pagesScanned: 32,
    totalIssues: 11,
    critical: 1,
    medium: 4,
    low: 6,
    trendPoints: [78, 82, 85, 89, 91, 93],
    auditRows: [
      {
        issue: "Canonical URL missing on paginated archive",
        page: "/docs/changelog",
        severity: "critical",
        category: "Technical",
        status: "Fix suggested",
      },
      {
        issue: "Thin body copy under 250 words",
        page: "/docs/quickstart",
        severity: "medium",
        category: "Content",
        status: "Review needed",
      },
      {
        issue: "3 diagram PNGs missing alt attributes",
        page: "/docs/architecture",
        severity: "medium",
        category: "Images",
        status: "Fix suggested",
      },
      {
        issue: "External link missing rel attribute",
        page: "/docs/integrations",
        severity: "low",
        category: "Links",
        status: "Advisory",
      },
    ],
    recommendations: [
      {
        title: "Add self-referencing canonical tags to changelog routes",
        priority: "High",
        reason:
          "Prevents duplicate-indexing signals across query parameters and archive views.",
        code: `<link rel="canonical" href="https://northstar-docs.example/docs/changelog" />`,
      },
      {
        title: "Expand /docs/quickstart with structured H2 subsections",
        priority: "Medium",
        reason:
          "Adding clear installation and verification headings improves long-tail technical search relevance.",
        code: `<h2>Prerequisites</h2>\n<h2>Install &amp; Verify</h2>`,
      },
    ],
  },
};

const TREND_LABELS = ["Audit 1", "Audit 2", "Audit 3", "Audit 4", "Audit 5", "Latest"];

export default function DashboardPreview() {
  const [selectedSite, setSelectedSite] = useState("acmesaas.example");
  const [activeTab, setActiveTab] = useState("overview");

  const data = SAMPLE_SITES[selectedSite];
  const total = data.totalIssues || 1;
  const criticalPct = Math.round((data.critical / total) * 100);
  const mediumPct = Math.round((data.medium / total) * 100);
  const lowPct = Math.max(0, 100 - criticalPct - mediumPct);

  // Build SVG polyline & area coordinates for the score trend chart
  const chartWidth = 420;
  const chartHeight = 148;
  const padX = 24;
  const padY = 18;
  const coords = data.trendPoints.map((val, idx) => {
    const x =
      padX + (idx / (data.trendPoints.length - 1)) * (chartWidth - padX * 2);
    const y =
      chartHeight - padY - ((val - 50) / 50) * (chartHeight - padY * 2);
    return { x, y, val };
  });

  const linePath = coords
    .map((pt, i) => `${i === 0 ? "M" : "L"} ${pt.x} ${pt.y}`)
    .join(" ");
  const areaPath = `${linePath} L ${coords[coords.length - 1].x} ${
    chartHeight - padY
  } L ${coords[0].x} ${chartHeight - padY} Z`;

  return (
    <section id="product-preview" className="sp-section">
      <div className="sp-container">
        <div className="sp-section-header">
          <span className="sp-eyebrow">Interactive Product Preview</span>
          <h2>See Your Complete SEO Picture in One Workspace</h2>
          <p>
            Explore how SEOPilot brings together crawl scores, issue severity
            breakdowns, audit tables, and AI recommendations in a single unified
            interface.
          </p>
        </div>

        <div className="sp-preview-shell">
          {/* Browser Chrome */}
          <div className="sp-window-bar">
            <div className="sp-window-dots" aria-hidden="true">
              <span />
              <span />
              <span />
            </div>
            <div className="sp-window-url">
              <Lock size={11} /> localhost:5173/analysis/{selectedSite}
            </div>
            <span className="sp-window-tag">Sample Audit Data</span>
          </div>

          <div className="sp-preview-app">
            {/* Sidebar */}
            <aside className="sp-preview-sidebar">
              <div className="sp-preview-brand">
                <span className="sp-brand-icon" style={{ width: 28, height: 28 }}>
                  <SearchCheck size={16} />
                </span>
                <span>SEOPilot</span>
              </div>

              <div className="sp-preview-nav" role="tablist" aria-label="Dashboard preview views">
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeTab === "overview"}
                  className={`sp-preview-nav-btn ${
                    activeTab === "overview" ? "sp-preview-nav-btn--active" : ""
                  }`}
                  onClick={() => setActiveTab("overview")}
                >
                  <LayoutDashboard size={16} /> Overview
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeTab === "issues"}
                  className={`sp-preview-nav-btn ${
                    activeTab === "issues" ? "sp-preview-nav-btn--active" : ""
                  }`}
                  onClick={() => setActiveTab("issues")}
                >
                  <FileWarning size={16} /> SEO Audit Results
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeTab === "ai"}
                  className={`sp-preview-nav-btn ${
                    activeTab === "ai" ? "sp-preview-nav-btn--active" : ""
                  }`}
                  onClick={() => setActiveTab("ai")}
                >
                  <Sparkles size={16} /> AI Recommendations
                </button>
              </div>

              <div className="sp-preview-side-card">
                <strong>Interactive Concept Preview</strong>
                Switch domains or views above to inspect how SEOPilot presents
                scores, audit rows, and AI fixes.
              </div>
            </aside>

            {/* Main Panel */}
            <div className="sp-preview-main">
              <div className="sp-preview-topbar">
                <div>
                  <h3>Website SEO Analysis</h3>
                  <p>
                    {data.domain} · {data.pagesScanned} pages crawled
                  </p>
                </div>

                <div className="sp-domain-switcher" aria-label="Select sample domain">
                  {Object.keys(SAMPLE_SITES).map((siteKey) => (
                    <button
                      key={siteKey}
                      type="button"
                      className={`sp-domain-btn ${
                        selectedSite === siteKey ? "sp-domain-btn--active" : ""
                      }`}
                      onClick={() => setSelectedSite(siteKey)}
                    >
                      {siteKey}
                    </button>
                  ))}
                </div>
              </div>

              {/* KPI Summary Row */}
              <div className="sp-kpi-grid">
                <div className="sp-kpi-card">
                  <span>SEO Score</span>
                  <strong>{data.score}/100</strong>
                  <small className="sp-text-emerald">{data.grade}</small>
                </div>
                <div className="sp-kpi-card">
                  <span>Website Health</span>
                  <strong>{data.health}</strong>
                  <small className="sp-text-blue">Crawlable</small>
                </div>
                <div className="sp-kpi-card">
                  <span>Total Issues</span>
                  <strong>{data.totalIssues}</strong>
                  <small style={{ color: "#64748b" }}>All severities</small>
                </div>
                <div className="sp-kpi-card">
                  <span>Critical Issues</span>
                  <strong className="sp-text-rose">{data.critical}</strong>
                  <small className="sp-text-rose">Fix first</small>
                </div>
                <div className="sp-kpi-card">
                  <span>Medium / Low</span>
                  <strong>
                    {data.medium} / {data.low}
                  </strong>
                  <small className="sp-text-amber">Review next</small>
                </div>
              </div>

              {/* Tab Content: Overview */}
              {activeTab === "overview" && (
                <>
                  <div className="sp-preview-charts">
                    <div className="sp-chart-card">
                      <div className="sp-chart-head">
                        <h4>SEO Score Progression</h4>
                        <span>Illustrative historical trend</span>
                      </div>
                      <svg
                        viewBox={`0 0 ${chartWidth} ${chartHeight}`}
                        style={{ width: "100%", height: "auto" }}
                        role="img"
                        aria-label="Sample SEO score trend chart"
                      >
                        <defs>
                          <linearGradient
                            id="trendAreaGrad"
                            x1="0"
                            y1="0"
                            x2="0"
                            y2="1"
                          >
                            <stop offset="0%" stopColor="#2563EB" stopOpacity="0.24" />
                            <stop offset="100%" stopColor="#2563EB" stopOpacity="0.01" />
                          </linearGradient>
                        </defs>
                        {[0, 1, 2].map((g) => {
                          const y = padY + (g / 2) * (chartHeight - padY * 2);
                          return (
                            <line
                              key={g}
                              x1={padX}
                              y1={y}
                              x2={chartWidth - padX}
                              y2={y}
                              stroke="#E8EFFA"
                              strokeDasharray="4 4"
                            />
                          );
                        })}
                        <path d={areaPath} fill="url(#trendAreaGrad)" />
                        <path
                          d={linePath}
                          fill="none"
                          stroke="#2563EB"
                          strokeWidth="2.8"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                        />
                        {coords.map((pt, idx) => (
                          <g key={TREND_LABELS[idx]}>
                            <circle
                              cx={pt.x}
                              cy={pt.y}
                              r="4.5"
                              fill="#FFFFFF"
                              stroke="#2563EB"
                              strokeWidth="2.4"
                            />
                            <text
                              x={pt.x}
                              y={chartHeight - 2}
                              textAnchor="middle"
                              fontSize="10"
                              fill="#64748B"
                            >
                              {TREND_LABELS[idx]}
                            </text>
                          </g>
                        ))}
                      </svg>
                    </div>

                    <div className="sp-chart-card">
                      <div className="sp-chart-head">
                        <h4>Issue Severity Breakdown</h4>
                        <span>{data.totalIssues} detected</span>
                      </div>
                      <div className="sp-sev-stack" aria-hidden="true">
                        <div
                          className="sp-sev-seg--critical"
                          style={{ width: `${criticalPct}%` }}
                        />
                        <div
                          className="sp-sev-seg--medium"
                          style={{ width: `${mediumPct}%` }}
                        />
                        <div
                          className="sp-sev-seg--low"
                          style={{ width: `${lowPct}%` }}
                        />
                      </div>
                      <div className="sp-sev-list">
                        <div className="sp-sev-row">
                          <span>
                            <i className="sp-dot sp-dot--rose" /> Critical Issues
                          </span>
                          <strong>
                            {data.critical} ({criticalPct}%)
                          </strong>
                        </div>
                        <div className="sp-sev-row">
                          <span>
                            <i className="sp-dot sp-dot--amber" /> Medium Issues
                          </span>
                          <strong>
                            {data.medium} ({mediumPct}%)
                          </strong>
                        </div>
                        <div className="sp-sev-row">
                          <span>
                            <i className="sp-dot sp-dot--blue" /> Low Issues
                          </span>
                          <strong>
                            {data.low} ({lowPct}%)
                          </strong>
                        </div>
                      </div>
                    </div>
                  </div>

                  {/* Audit Table Snapshot */}
                  <div className="sp-preview-table-wrap">
                    <div className="sp-preview-table-head">
                      <h4>Recent SEO Audit Results</h4>
                      <span className="sp-demo-tag">
                        <Info size={12} /> Sample rows
                      </span>
                    </div>
                    <div className="sp-table-scroll">
                      <table className="sp-table">
                        <thead>
                          <tr>
                            <th>Detected Issue</th>
                            <th>Page</th>
                            <th>Category</th>
                            <th>Severity</th>
                            <th>Action State</th>
                          </tr>
                        </thead>
                        <tbody>
                          {data.auditRows.slice(0, 4).map((row) => (
                            <tr key={`${row.issue}-${row.page}`}>
                              <td>{row.issue}</td>
                              <td>
                                <span className="sp-mono-url">{row.page}</span>
                              </td>
                              <td>{row.category}</td>
                              <td>
                                <span
                                  className={`sp-sev-badge sp-sev-badge--${row.severity}`}
                                >
                                  {row.severity}
                                </span>
                              </td>
                              <td>{row.status}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                </>
              )}

              {/* Tab Content: Full Audit Results */}
              {activeTab === "issues" && (
                <div className="sp-preview-table-wrap">
                  <div className="sp-preview-table-head">
                    <h4>Complete Audit Findings ({data.auditRows.length} shown)</h4>
                    <span className="sp-demo-tag">
                      <AlertTriangle size={12} /> Grouped by root cause
                    </span>
                  </div>
                  <div className="sp-table-scroll">
                    <table className="sp-table">
                      <thead>
                        <tr>
                          <th>Detected Issue</th>
                          <th>Page</th>
                          <th>Category</th>
                          <th>Severity</th>
                          <th>Action State</th>
                        </tr>
                      </thead>
                      <tbody>
                        {data.auditRows.map((row) => (
                          <tr key={`${row.issue}-${row.page}`}>
                            <td>{row.issue}</td>
                            <td>
                              <span className="sp-mono-url">{row.page}</span>
                            </td>
                            <td>{row.category}</td>
                            <td>
                              <span
                                className={`sp-sev-badge sp-sev-badge--${row.severity}`}
                              >
                                {row.severity}
                              </span>
                            </td>
                            <td>{row.status}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* Tab Content: AI Recommendations */}
              {activeTab === "ai" && (
                <div className="sp-ai-rec-list">
                  {data.recommendations.map((rec) => (
                    <div className="sp-ai-rec-card" key={rec.title}>
                      <div className="sp-ai-rec-top">
                        <strong>{rec.title}</strong>
                        <span
                          className={`sp-sev-badge ${
                            rec.priority === "High"
                              ? "sp-sev-badge--critical"
                              : "sp-sev-badge--medium"
                          }`}
                        >
                          {rec.priority} Priority
                        </span>
                      </div>
                      <p>{rec.reason}</p>
                      <pre className="sp-code-snippet">
                        <code>{rec.code}</code>
                      </pre>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
