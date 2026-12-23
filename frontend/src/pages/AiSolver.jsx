import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import {
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Bot,
  Check,
  CheckCheck,
  CheckCircle2,
  Code2,
  Copy,
  Cpu,
  Download,
  Eye,
  FileCode2,
  Globe,
  MessageSquare,
  Rocket,
  Send,
  ShieldCheck,
  Sparkles,
  Trash2,
  TrendingUp,
  X,
} from "lucide-react";

import {
  analyzePageHtml,
  applyFixesAndValidate,
  askAiAssistant,
  fetchPageHtmlForSolver,
  getAiStatus,
  solveIssuesWithAi,
} from "../services/aiService";
import { getSeoPages, getSeoReport } from "../services/seoService";
import { useAuth } from "../hooks/useAuth";
import EmptyState from "../components/EmptyState";
import TechnologyFinder from "../components/TechnologyFinder";

const STARTER_QUESTIONS = [
  "Write an SEO-optimized <head> section (title + meta description) for my homepage",
  "Suggest 5 blog post topics to bring organic traffic to this website",
  "How should I structure internal links across my main pages?",
  "Which technology on my website should I change for better SEO, and why?",
];

function severityBadgeClass(severity) {
  const val = String(severity || "Low").toLowerCase();
  if (val === "high" || val === "critical") return "text-bg-danger";
  if (val === "medium" || val === "warning") return "text-bg-warning";
  if (val === "info") return "text-bg-secondary";
  return "text-bg-light border text-primary";
}

export default function AiSolver() {
  const { websiteId } = useParams();
  const { subscription, credits, refreshUser } = useAuth();
  const hasAiAccess = Boolean(subscription?.features?.ai_seo_optimization);
  const [searchParams] = useSearchParams();
  const initialPageUrlParam = searchParams.get("pageUrl") || "";

  const [activeTab, setActiveTab] = useState("code-fixer");

  // { configured, credit_costs }; null until known
  const [aiStatus, setAiStatus] = useState(null);

  // Website crawled pages for 1-click HTML loading
  const [websiteUrl, setWebsiteUrl] = useState("");
  const [crawledPages, setCrawledPages] = useState([]);
  const [selectedPageUrl, setSelectedPageUrl] = useState("");
  const [loadingPageHtml, setLoadingPageHtml] = useState(false);

  // Tab 1: HTML Analyzer, Per-Issue Suggestions, Preview/Apply & Validation
  const [pageUrlInput, setPageUrlInput] = useState("");
  const [originalCode, setOriginalCode] = useState("");
  const [analyzing, setAnalyzing] = useState(false);
  const [analysisResult, setAnalysisResult] = useState(null);
  const [suggestions, setSuggestions] = useState([]);

  const [applying, setApplying] = useState(false);
  const [appliedResult, setAppliedResult] = useState(null);
  const [copiedCode, setCopiedCode] = useState(false);
  const [copiedSugId, setCopiedSugId] = useState("");

  // Tab 2 & 3: Action plan & Schema
  const [busyStrategy, setBusyStrategy] = useState(false);
  const [strategyResult, setStrategyResult] = useState(null);

  // Tab 4: Ask AI Q&A
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [qaHistory, setQaHistory] = useState([]);

  const [error, setError] = useState("");

  useEffect(() => {
    getAiStatus()
      .then(setAiStatus)
      .catch(() => setAiStatus(null));

    Promise.all([
      getSeoReport(websiteId).catch(() => null),
      getSeoPages(websiteId, { page: 1, limit: 100 }).catch(() => null),
    ]).then(([repData, pagesData]) => {
      const siteUrl = repData?.report?.website_url || "";
      setWebsiteUrl(siteUrl);
      const preferredUrl = initialPageUrlParam || siteUrl;
      setPageUrlInput((prev) => prev || preferredUrl);

      const list = pagesData?.pages || [];
      setCrawledPages(list);
      if (initialPageUrlParam) {
        setSelectedPageUrl(initialPageUrlParam);
      } else if (list.length > 0) {
        setSelectedPageUrl(list[0].url);
      } else if (siteUrl) {
        setSelectedPageUrl(siteUrl);
      }
    });
  }, [websiteId, initialPageUrlParam]);

  const handleLoadLivePageHtml = async () => {
    const target = (selectedPageUrl || pageUrlInput || websiteUrl).trim();
    if (!target) return;

    setLoadingPageHtml(true);
    setError("");
    setAnalysisResult(null);
    setSuggestions([]);
    setAppliedResult(null);

    try {
      const data = await fetchPageHtmlForSolver(websiteId, target);
      setOriginalCode(data.html || "");
      setPageUrlInput(data.page_url || target);
    } catch (err) {
      setError(err.message || "Could not fetch HTML for this page.");
    } finally {
      setLoadingPageHtml(false);
    }
  };

  // Step 1: Analyze HTML & generate per-issue suggestions
  const handleAnalyze = async () => {
    if (!originalCode.trim()) {
      setError("Please paste your webpage HTML or load a crawled page first.");
      return;
    }

    setAnalyzing(true);
    setError("");
    setAppliedResult(null);
    setCopiedCode(false);

    try {
      const data = await analyzePageHtml(
        websiteId,
        originalCode,
        (pageUrlInput || websiteUrl).trim()
      );
      setAnalysisResult(data);
      setSuggestions(
        (data.suggestions || []).map((s) => ({ ...s, accepted: true }))
      );
      await refreshUser();
    } catch (err) {
      setError(err.message || "Unable to analyze this HTML.");
    } finally {
      setAnalyzing(false);
    }
  };

  // Toggle accept/reject for an individual suggestion
  const handleToggleSuggestion = (id, accepted) => {
    setSuggestions((prev) =>
      prev.map((s) => (s.id === id ? { ...s, accepted } : s))
    );
  };

  const handleSetAllSuggestions = (accepted) => {
    setSuggestions((prev) => prev.map((s) => ({ ...s, accepted })));
  };

  // Step 2: Preview Changes (apply currently accepted suggestions) OR Apply All
  const handleApplyAndValidate = async (applyAllOverride = false) => {
    const chosen = applyAllOverride
      ? suggestions
      : suggestions.filter((s) => s.accepted);

    if (applyAllOverride) {
      handleSetAllSuggestions(true);
    }

    if (!chosen.length) {
      setError("Select at least one suggestion to preview or apply.");
      return;
    }

    setApplying(true);
    setError("");
    setCopiedCode(false);

    try {
      const data = await applyFixesAndValidate(
        websiteId,
        originalCode,
        (pageUrlInput || websiteUrl).trim(),
        chosen
      );
      setAppliedResult(data);
    } catch (err) {
      setError(err.message || "Unable to apply and validate fixes.");
    } finally {
      setApplying(false);
    }
  };

  const handleCopySuggestionCode = async (sug) => {
    if (!sug?.corrected_html) return;
    try {
      await navigator.clipboard.writeText(sug.corrected_html);
      setCopiedSugId(sug.id);
      window.setTimeout(() => setCopiedSugId(""), 2000);
    } catch {
      setError("Could not copy automatically. Please select and copy from the box.");
    }
  };

  const handleCopyCorrectedHtml = async () => {
    const code = appliedResult?.corrected_html;
    if (!code) return;
    try {
      await navigator.clipboard.writeText(code);
      setCopiedCode(true);
      window.setTimeout(() => setCopiedCode(false), 2000);
    } catch {
      setError("Could not copy automatically. Select and copy from the Corrected HTML box.");
    }
  };

  const handleDownloadCorrectedHtml = () => {
    const code = appliedResult?.corrected_html;
    if (!code) return;

    let baseName = "corrected-page.html";
    try {
      const pathSeg = new URL(pageUrlInput || websiteUrl || "https://example.com").pathname
        .split("/")
        .filter(Boolean)
        .pop();
      if (pathSeg) {
        const clean = pathSeg.replace(/[^a-zA-Z0-9._-]/g, "-");
        baseName = clean.includes(".")
          ? clean.replace(/(\.[^.]+)$/, "-seo-fixed$1")
          : `${clean}-seo-fixed.html`;
      }
    } catch {
      baseName = "corrected-page-seo-fixed.html";
    }

    const blob = new Blob([code], { type: "text/html;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = baseName;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    window.setTimeout(() => URL.revokeObjectURL(url), 60000);
  };

  // Action plan & Schema
  const handleGenerateStrategy = async () => {
    setBusyStrategy(true);
    setError("");
    try {
      const data = await solveIssuesWithAi(websiteId);
      setStrategyResult(data);
      await refreshUser();
    } catch (err) {
      setError(err.message || "Unable to generate AI SEO plan.");
    } finally {
      setBusyStrategy(false);
    }
  };

  const handleAsk = async (promptText) => {
    const query = (promptText ?? question).trim();
    if (!query || asking) return;

    setAsking(true);
    setError("");
    setQuestion("");

    try {
      const data = await askAiAssistant(websiteId, query);
      setQaHistory((prev) => [
        ...prev,
        { question: query, answer: data.answer, engine: data.engine },
      ]);
      await refreshUser();
    } catch (err) {
      setError(err.message || "Unable to get an answer.");
    } finally {
      setAsking(false);
    }
  };

  const acceptedCount = useMemo(
    () => suggestions.filter((s) => s.accepted).length,
    [suggestions]
  );

  const solution = strategyResult?.solution || null;
  const creditNote = (name) =>
    aiStatus?.credit_costs?.[name]
      ? ` (${aiStatus.credit_costs[name]} credits)`
      : "";
  const solvedIssues = solution?.solved_issues || [];
  const keywords = Array.isArray(solution?.keyword_opportunities)
    ? solution.keyword_opportunities
    : [];
  const growthUpgrades = Array.isArray(solution?.growth_upgrades)
    ? solution.growth_upgrades
    : [];

  return (
    <div className="fade-in">
      {/* Page Header */}
      <div className="page-heading">
        <div>
          <span className="eyebrow">AI ASSISTANT</span>
          <h2>Solve issues with AI</h2>
          <p>
            Fix a page&apos;s HTML, get an action plan for your website, or ask a
            question. Credits are used only when the AI answers.
          </p>
        </div>

        <div className="d-flex flex-wrap align-items-center gap-2">
          <Link
            to={`/analysis/${websiteId}`}
            className="btn btn-sm btn-outline-secondary px-3 py-2"
          >
            <ArrowLeft size={14} />
            Back to analysis
          </Link>

          {!["code-fixer", "technology"].includes(activeTab) && (
            <button
              type="button"
              className="btn btn-sm btn-primary px-3 py-2"
              disabled={busyStrategy}
              onClick={handleGenerateStrategy}
            >
              <Sparkles size={14} />
              {busyStrategy ? "Writing your plan..." : `Create AI plan${creditNote("ai_solve")}`}
            </button>
          )}
        </div>
      </div>

      {aiStatus?.configured === false && (
        <div className="alert alert-warning d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
          <span>
            The AI is not set up yet, so it cannot answer. Your free code fixes
            still work.
          </span>
          <Link to={`/fixes/${websiteId}`} className="btn btn-sm btn-outline-primary">
            Open ready-made code fixes
          </Link>
        </div>
      )}

      {!hasAiAccess && (
        <div className="alert alert-warning d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
          <span>
            AI SEO Solver requires a Professional (100 credits) or Business (500 credits) subscription. Basic plan users do not have AI access.
          </span>
          <Link to="/billing" className="btn btn-sm btn-primary">
            Upgrade Plan
          </Link>
        </div>
      )}

      {hasAiAccess && (
        <div className="fixes-notice mb-3">
          <span>
            Active Plan: <strong>{subscription?.plan_name}</strong> · Remaining AI Credits:{" "}
            <strong className="text-primary">{credits?.remaining ?? 0}</strong>
          </span>
          <Link to="/billing" className="text-link">
            View Credit History →
          </Link>
        </div>
      )}

      {error && <div className="alert alert-warning mb-3">{error}</div>}

      {/* Tabs */}
      <div className="solver-tabs" role="tablist">
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "code-fixer"}
          className={`solver-tab ${activeTab === "code-fixer" ? "active" : ""}`}
          onClick={() => setActiveTab("code-fixer")}
        >
          <FileCode2 size={15} />
          Fix a page&apos;s HTML
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "growth"}
          className={`solver-tab ${activeTab === "growth" ? "active" : ""}`}
          onClick={() => setActiveTab("growth")}
        >
          <TrendingUp size={15} />
          Action plan
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "schema"}
          className={`solver-tab ${activeTab === "schema" ? "active" : ""}`}
          onClick={() => setActiveTab("schema")}
        >
          <Code2 size={15} />
          Schema Markup
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "ask"}
          className={`solver-tab ${activeTab === "ask" ? "active" : ""}`}
          onClick={() => setActiveTab("ask")}
        >
          <MessageSquare size={15} />
          Ask AI
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "technology"}
          className={`solver-tab ${activeTab === "technology" ? "active" : ""}`}
          onClick={() => setActiveTab("technology")}
        >
          <Cpu size={15} />
          Technology
        </button>
      </div>

      {activeTab === "technology" && <TechnologyFinder websiteId={websiteId} />}

      {/* TAB 1: HTML FIXER + SUGGESTIONS + PREVIEW/APPLY + VALIDATION */}
      {activeTab === "code-fixer" && (
        <div className="fixes-stack">
          {/* Step 1: Load or Paste Original HTML */}
          <section className="code-pane">
            <div className="code-pane-head">
              <div className="d-flex align-items-center gap-2">
                <FileCode2 size={16} className="text-primary" />
                <strong>Step 1: Load or Paste Original Webpage HTML</strong>
              </div>

              <div className="d-flex align-items-center flex-wrap gap-2">
                {crawledPages.length > 0 && (
                  <>
                    <select
                      className="form-select form-select-sm"
                      style={{ maxWidth: 260 }}
                      value={selectedPageUrl}
                      onChange={(e) => {
                        setSelectedPageUrl(e.target.value);
                        setPageUrlInput(e.target.value);
                      }}
                    >
                      {crawledPages.map((p) => (
                        <option key={p.id || p.url} value={p.url}>
                          {p.url}
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      className="btn btn-sm btn-outline-primary"
                      disabled={loadingPageHtml}
                      onClick={handleLoadLivePageHtml}
                    >
                      <Globe size={13} />
                      {loadingPageHtml ? "Loading..." : "Load Page HTML"}
                    </button>
                  </>
                )}

                {originalCode && (
                  <button
                    type="button"
                    className="btn btn-sm btn-outline-secondary"
                    title="Clear HTML"
                    onClick={() => {
                      setOriginalCode("");
                      setAnalysisResult(null);
                      setSuggestions([]);
                      setAppliedResult(null);
                    }}
                  >
                    <Trash2 size={14} />
                  </button>
                )}
              </div>
            </div>

            <div className="px-3 pt-3 pb-2 border-bottom bg-light d-flex align-items-center flex-wrap gap-2">
              <label className="small fw-semibold m-0 text-muted" htmlFor="solver-page-url">
                Actual Page URL (used for canonical &amp; Open Graph):
              </label>
              <input
                id="solver-page-url"
                type="text"
                className="form-control form-control-sm flex-grow-1"
                style={{ maxWidth: 420 }}
                placeholder="https://yourwebsite.com/about.php"
                value={pageUrlInput}
                onChange={(e) => setPageUrlInput(e.target.value)}
              />
            </div>

            <textarea
              className="code-editor-area"
              style={{ minHeight: 260 }}
              placeholder="Paste your original HTML, PHP, or template code here — or select a crawled page above and click Load Page HTML..."
              value={originalCode}
              onChange={(e) => setOriginalCode(e.target.value)}
              spellCheck={false}
            />

            <div className="code-pane-foot">
              <span className="text-muted small">
                {originalCode.length > 0
                  ? `${originalCode.split("\n").length} line(s) · ${originalCode.length} chars · CSS, JS & layout stay untouched`
                  : "Only HTML elements tied to real SEO issues will be modified"}
              </span>

              <button
                type="button"
                className="btn btn-sm btn-primary px-3 py-2"
                disabled={analyzing || !originalCode.trim()}
                onClick={handleAnalyze}
              >
                <Sparkles size={14} />
                {analyzing
                  ? "Analyzing the page..."
                  : `Analyze with AI${creditNote("ai_analyze_code")}`}
              </button>
            </div>
          </section>

          {/* Shown when no AI answer was used */}
          {analysisResult?.notice && (
            <div className="alert alert-warning mb-0 d-flex align-items-center gap-2 small">
              <AlertTriangle size={16} className="flex-shrink-0" />
              <span>{analysisResult.notice}</span>
            </div>
          )}

          {/* Webpage Understanding Summary */}
          {analysisResult?.page_summary && (
            <section className="fix-card">
              <div className="d-flex align-items-center justify-content-between flex-wrap gap-2">
                <div>
                  <span className="eyebrow" style={{ color: "#5856e8" }}>
                    WEBPAGE UNDERSTANDING · {analysisResult.engine?.toUpperCase()}
                  </span>
                  <h5 className="mt-1 mb-1">{analysisResult.page_summary.page_url}</h5>
                  <p className="fix-card-desc mb-0">
                    {analysisResult.page_summary.page_purpose}
                  </p>
                </div>

                <div className="d-flex flex-wrap gap-2">
                  <span className="fixes-counter-pill">
                    Initial Score: {analysisResult.initial_audit?.score ?? 0}/100
                  </span>
                  <span className="fixes-counter-pill pending">
                    {analysisResult.initial_audit?.issue_count ?? 0} Issue(s) Found
                  </span>
                  <span className="fixes-counter-pill">
                    {analysisResult.page_summary.word_count ?? 0} Words
                  </span>
                </div>
              </div>
            </section>
          )}

          {/* Step 2: Per-Issue AI Suggestions with Accept / Reject + Preview Changes + Apply All */}
          {suggestions.length > 0 && (
            <div className="fixes-stack">
              <div className="fixes-notice mb-0">
                <div className="d-flex align-items-center flex-wrap gap-2">
                  <strong>
                    Step 2: Review Suggestions ({acceptedCount} of {suggestions.length} accepted)
                  </strong>
                  <button
                    type="button"
                    className="btn btn-sm btn-outline-secondary py-1"
                    onClick={() => handleSetAllSuggestions(true)}
                  >
                    Accept All
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm btn-outline-secondary py-1"
                    onClick={() => handleSetAllSuggestions(false)}
                  >
                    Reject All
                  </button>
                </div>

                <div className="d-flex flex-wrap gap-2">
                  <button
                    type="button"
                    className="btn btn-sm btn-outline-primary px-3 py-2"
                    disabled={applying || acceptedCount === 0}
                    onClick={() => handleApplyAndValidate(false)}
                  >
                    <Eye size={14} />
                    {applying ? "Validating..." : `Preview Changes (${acceptedCount})`}
                  </button>

                  <button
                    type="button"
                    className="btn btn-sm btn-primary px-3 py-2"
                    disabled={applying}
                    onClick={() => handleApplyAndValidate(true)}
                  >
                    <CheckCheck size={14} />
                    {applying ? "Applying..." : "Apply All"}
                  </button>
                </div>
              </div>

              {suggestions.map((sug) => (
                <article
                  key={sug.id}
                  className="fix-card"
                  style={{
                    opacity: sug.accepted ? 1 : 0.62,
                    borderColor: sug.accepted ? "#c7d2fe" : "#e6ecf5",
                  }}
                >
                  <div className="fix-card-top">
                    <div className="fix-card-title-group">
                      <div className="fix-card-icon">
                        <Sparkles size={17} />
                      </div>
                      <div>
                        <h5>{sug.issue_name}</h5>
                        <div className="fix-card-meta">
                          <span className={`badge rounded-pill ${severityBadgeClass(sug.severity)}`}>
                            {sug.severity}
                          </span>
                          <span className="fix-meta-pill">{sug.category}</span>
                          <span
                            className={`badge rounded-pill ${
                              sug.accepted ? "text-bg-success" : "text-bg-secondary"
                            }`}
                          >
                            {sug.accepted ? "Accepted" : "Rejected"}
                          </span>
                        </div>
                        <p className="fix-card-desc">{sug.explanation}</p>
                      </div>
                    </div>

                    <div className="d-flex gap-2 flex-shrink-0">
                      <button
                        type="button"
                        className={`btn btn-sm ${
                          sug.accepted ? "btn-success" : "btn-outline-success"
                        }`}
                        onClick={() => handleToggleSuggestion(sug.id, true)}
                      >
                        <Check size={14} />
                        Accept
                      </button>
                      <button
                        type="button"
                        className={`btn btn-sm ${
                          !sug.accepted ? "btn-danger" : "btn-outline-danger"
                        }`}
                        onClick={() => handleToggleSuggestion(sug.id, false)}
                      >
                        <X size={14} />
                        Reject
                      </button>
                    </div>
                  </div>

                  <div className="fix-diff-grid">
                    <div className="fix-diff-box before">
                      <div className="fix-diff-head">Original HTML</div>
                      <pre className="fix-diff-code">{sug.original_html}</pre>
                    </div>

                    <div className="fix-diff-box after">
                      <div className="fix-diff-head d-flex align-items-center justify-content-between">
                        <span>Suggested correction</span>
                        <button
                          type="button"
                          className="btn btn-sm btn-link text-decoration-none p-0 text-success fw-bold d-inline-flex align-items-center gap-1"
                          style={{ fontSize: 11 }}
                          onClick={() => handleCopySuggestionCode(sug)}
                        >
                          {copiedSugId === sug.id ? <Check size={12} /> : <Copy size={12} />}
                          {copiedSugId === sug.id ? "Copied" : "Copy"}
                        </button>
                      </div>
                      <pre className="fix-diff-code">{sug.corrected_html}</pre>
                    </div>
                  </div>
                </article>
              ))}
            </div>
          )}

          {/* Step 3: Post-Apply SEO Re-Validation + Corrected HTML + Download */}
          {appliedResult && (
            <div className="fixes-stack">
              {/* Real Validation Report */}
              <section className="fix-card">
                <div className="d-flex align-items-center justify-content-between flex-wrap gap-3">
                  <div className="d-flex align-items-center gap-2">
                    <ShieldCheck size={20} className="text-success" />
                    <div>
                      <h5 className="m-0">SEO Re-Validation Results</h5>
                      <small className="text-muted">
                        Issues are marked fixed only after re-running the SEO analyzer on the corrected HTML.
                      </small>
                    </div>
                  </div>

                  <div className="solver-score-lift">
                    <div>
                      <span>Before</span>
                      <strong>{appliedResult.validation?.before_score ?? 0}</strong>
                    </div>
                    <ArrowRight size={18} className="text-primary" />
                    <div className="projected">
                      <span>After (Verified)</span>
                      <strong>{appliedResult.validation?.after_score ?? 0}</strong>
                    </div>
                  </div>
                </div>

                {/* Confirmed Fixed */}
                <div>
                  <strong className="small text-success d-block mb-2">
                    Confirmed Fixed ({appliedResult.validation?.confirmed_fixed?.length || 0})
                  </strong>
                  {(appliedResult.validation?.confirmed_fixed || []).length > 0 ? (
                    <div className="d-flex flex-wrap gap-2">
                      {appliedResult.validation.confirmed_fixed.map((title) => (
                        <span
                          key={title}
                          className="badge text-bg-success d-inline-flex align-items-center gap-1 p-2"
                        >
                          <CheckCircle2 size={13} />
                          {title}
                        </span>
                      ))}
                    </div>
                  ) : (
                    <span className="small text-muted">
                      No additional analyzer rules cleared with the currently selected changes.
                    </span>
                  )}
                </div>

                {/* Remaining Issues */}
                <div>
                  <strong className="small text-dark d-block mb-2">
                    Remaining Issues ({appliedResult.validation?.remaining_issues?.length || 0})
                  </strong>
                  {(appliedResult.validation?.remaining_issues || []).length > 0 ? (
                    <div className="d-grid gap-2">
                      {appliedResult.validation.remaining_issues.map((rem, idx) => (
                        <div
                          key={`${rem.title}-${idx}`}
                          className="p-2 px-3 rounded border bg-light d-flex align-items-start justify-content-between flex-wrap gap-2 small"
                        >
                          <div>
                            <AlertCircle size={14} className="text-warning me-2" />
                            <strong className="text-dark">{rem.title}</strong>
                            {rem.current_value && (
                              <span className="text-muted ms-2">({rem.current_value})</span>
                            )}
                          </div>
                          <span className={`badge rounded-pill ${severityBadgeClass(rem.severity)}`}>
                            {rem.severity}
                          </span>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="alert alert-success mb-0 py-2 small">
                      All on-page HTML SEO issues detected in this file are confirmed fixed!
                    </div>
                  )}
                </div>
              </section>

              {/* Corrected HTML Box + Copy & Download */}
              <section className="code-pane code-pane--fixed">
                <div className="code-pane-head">
                  <div className="d-flex align-items-center gap-2">
                    <CheckCircle2 size={16} className="text-success" />
                    <strong>
                      Step 3: Corrected HTML ({appliedResult.applied_count} fix
                      {appliedResult.applied_count === 1 ? "" : "es"} applied)
                    </strong>
                  </div>

                  <div className="d-flex align-items-center gap-2">
                    <button
                      type="button"
                      className="btn btn-sm btn-outline-secondary"
                      onClick={handleCopyCorrectedHtml}
                    >
                      {copiedCode ? <Check size={14} /> : <Copy size={14} />}
                      {copiedCode ? "Copied" : "Copy HTML"}
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm btn-primary"
                      onClick={handleDownloadCorrectedHtml}
                    >
                      <Download size={14} />
                      Download Corrected HTML
                    </button>
                  </div>
                </div>

                <textarea
                  className="code-editor-area code-editor-area--output"
                  style={{ minHeight: 320 }}
                  value={appliedResult.corrected_html || ""}
                  readOnly
                  spellCheck={false}
                />

                <div className="code-pane-foot">
                  <span className="text-muted small">
                    {(appliedResult.corrected_html || "").split("\n").length} line(s) ·
                    Design, CSS, JS, and unrelated content preserved intact
                  </span>
                </div>
              </section>
            </div>
          )}
        </div>
      )}

      {/* TAB 2: Action plan */}
      {activeTab === "growth" && (
        <>
          {solution && (
            <div className="solver-summary-card">
              <div className="solver-summary-text">
                <div className="d-flex align-items-center gap-2 mb-2">
                  <Bot size={18} className="text-primary" />
                  <span className="eyebrow m-0" style={{ color: "#5856e8" }}>
                    SUMMARY · {strategyResult.engine?.toUpperCase()}
                  </span>
                </div>
                <h4>{strategyResult.website_url}</h4>
                <p>{solution.executive_summary}</p>
              </div>

              <span className="fixes-counter-pill">
                Score now: {strategyResult.current_score ?? 0}/100
              </span>
            </div>
          )}

          {solution ? (
            <div className="fixes-stack mt-3">
              {solvedIssues.length > 0 && (
                <section className="fix-card">
                  <div className="d-flex align-items-center gap-2">
                    <CheckCheck size={18} className="text-primary" />
                    <h5 className="m-0">Fix these issues first</h5>
                  </div>
                  {solvedIssues.map((item) => (
                    <div className="solver-kw-card" key={item.issue_title}>
                      <div className="d-flex align-items-center justify-content-between gap-2 mb-2">
                        <strong>{item.issue_title}</strong>
                        <span className={`badge rounded-pill ${severityBadgeClass(item.severity)}`}>
                          {item.severity}
                        </span>
                      </div>
                      <p className="fix-card-desc mb-2">{item.root_cause}</p>
                      <p className="fix-card-desc mb-2">
                        <strong>What to do:</strong> {item.solution_summary}
                      </p>
                      {item.ready_code && (
                        <div className="fix-diff-box after mb-2">
                          <pre className="fix-diff-code">{item.ready_code}</pre>
                        </div>
                      )}
                      <small className="text-muted">
                        How to check: {item.verification_step}
                      </small>
                    </div>
                  ))}
                </section>
              )}

              <section className="fix-card">
                <div className="d-flex align-items-center gap-2">
                  <TrendingUp size={18} className="text-primary" />
                  <h5 className="m-0">Keywords to target</h5>
                </div>
                <div className="solver-kw-grid">
                  {keywords.map((kw, idx) => (
                    <div className="solver-kw-card" key={`${kw.keyword}-${idx}`}>
                      <div className="d-flex align-items-center justify-content-between gap-2 mb-2">
                        <strong>{kw.keyword}</strong>
                        <span className="fix-meta-pill">{kw.intent}</span>
                      </div>
                      <p className="fix-card-desc mb-2">{kw.reason}</p>
                      <small className="text-muted">Target: {kw.target_page}</small>
                    </div>
                  ))}
                </div>
              </section>

              <section className="fix-card">
                <div className="d-flex align-items-center gap-2">
                  <Rocket size={18} className="text-primary" />
                  <h5 className="m-0">More ways to grow</h5>
                </div>
                <div className="solver-kw-grid">
                  {growthUpgrades.map((up, idx) => (
                    <div className="solver-kw-card" key={`${up.title}-${idx}`}>
                      <div className="d-flex align-items-center justify-content-between gap-2 mb-2">
                        <strong>{up.title}</strong>
                        <span className={`badge rounded-pill ${severityBadgeClass(up.impact)}`}>
                          {up.impact} Impact
                        </span>
                      </div>
                      <p className="fix-card-desc">{up.details}</p>
                    </div>
                  ))}
                </div>
              </section>
            </div>
          ) : (
            <section className="content-panel">
              <EmptyState
                title="No plan yet"
                description="Click Create AI plan above. The AI reads your latest audit and writes fixes, keywords and next steps."
              />
            </section>
          )}
        </>
      )}

      {/* TAB 3: Schema Markup */}
      {activeTab === "schema" && (
        <>
          {solution?.schema_markup ? (
            <article className="fix-card">
              <div className="fix-card-title-group">
                <div className="fix-card-icon">
                  <Code2 size={18} />
                </div>
                <div>
                  <h5>Structured Data (JSON-LD Schema.org)</h5>
                  <p className="fix-card-desc">
                    Replace any text in [brackets], then paste this inside your homepage <code>&lt;head&gt;</code> tag.
                  </p>
                </div>
              </div>

              <div className="fix-diff-box after">
                <div className="fix-diff-head">JSON-LD Schema Snippet</div>
                <pre className="fix-diff-code">{solution.schema_markup}</pre>
              </div>
            </article>
          ) : (
            <section className="content-panel">
              <EmptyState
                title="No Schema markup generated yet"
                description="Click Create AI plan above. The plan includes this code."
              />
            </section>
          )}
        </>
      )}

      {/* TAB 4: Ask AI */}
      {activeTab === "ask" && (
        <section className="fix-card">
          <div>
            <h5 className="mb-1">Ask the AI about your website</h5>
            <p className="fix-card-desc">
              The AI answers using your latest audit{creditNote("ai_ask")}.
            </p>
          </div>

          <div className="d-flex flex-wrap gap-2">
            {STARTER_QUESTIONS.map((q) => (
              <button
                key={q}
                type="button"
                className="btn btn-sm btn-outline-secondary"
                disabled={asking}
                onClick={() => handleAsk(q)}
              >
                {q}
              </button>
            ))}
          </div>

          <form
            className="solver-ask-form"
            onSubmit={(e) => {
              e.preventDefault();
              handleAsk();
            }}
          >
            <input
              type="text"
              className="form-control"
              placeholder="Ask anything (e.g., Write an SEO title and meta description for my contact page)..."
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              disabled={asking}
            />
            <button
              type="submit"
              className="btn btn-primary px-4"
              disabled={asking || !question.trim()}
            >
              <Send size={15} />
              {asking ? "Thinking..." : "Ask"}
            </button>
          </form>

          {qaHistory.length > 0 && (
            <div className="fixes-stack mt-2">
              {qaHistory.map((entry, idx) => (
                <div className="solver-qa-item" key={idx}>
                  <div className="solver-qa-q d-flex justify-content-between">
                    <span>
                      <strong>You:</strong> {entry.question}
                    </span>
                    {entry.engine && (
                      <span className="badge text-bg-light border text-muted">
                        {entry.engine}
                      </span>
                    )}
                  </div>
                  <pre className="solver-qa-a">{entry.answer}</pre>
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
