/* SEOPILOT – AI SEO ANALYZER WordPress Admin Controller */
(function () {
  "use strict";

  const cfg = window.SEOPilotConfig || {};
  const state = {
    activeTab: "overview",
    status: cfg.initialStatus || { connected: false, mode: "free", credits: { remaining: 0 } },
    hasApiKey: Boolean(cfg.hasApiKey),
    maskedApiKey: cfg.maskedApiKey || "",
    reports: Array.isArray(cfg.cachedReports) ? cfg.cachedReports : [],
    latestReport: (Array.isArray(cfg.cachedReports) && cfg.cachedReports[0]) || null,
    aiRecommendations: [],
    aiOptimization: null,
    aiContent: null,
    creditData: null,
    busy: false,
  };

  const UPGRADE_MESSAGE =
    cfg.upgradeMessage ||
    "Unlock AI-powered SEO features by creating a SEOPilot account and subscribing to a Professional or Business plan.";

  function esc(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function isPremium() {
    return Boolean(
      state.status &&
        state.status.connected &&
        state.status.mode === "premium" &&
        state.status.subscription &&
        state.status.subscription.is_active
    );
  }

  function showNotice(message, type) {
    const el = document.getElementById("sp-global-notice");
    if (!el) return;
    if (!message) {
      el.style.display = "none";
      return;
    }
    el.className = "sp-notice " + (type || "info");
    el.textContent = message;
    el.style.display = "block";
  }

  async function wpAjax(action, data) {
    const form = new FormData();
    form.append("action", action);
    form.append("nonce", cfg.nonce || "");
    Object.keys(data || {}).forEach(function (key) {
      const val = data[key];
      form.append(key, typeof val === "object" ? JSON.stringify(val) : String(val));
    });

    const resp = await fetch(cfg.ajaxUrl, { method: "POST", body: form, credentials: "same-origin" });
    const json = await resp.json();
    if (!json.success) {
      throw new Error((json.data && json.data.message) || "Request failed.");
    }
    return json.data;
  }

  function updateChrome() {
    const planPill = document.getElementById("sp-sidebar-plan-label");
    const creditsChip = document.getElementById("sp-topbar-credits");
    const creditsVal = document.getElementById("sp-topbar-credits-val");
    const premium = isPremium();

    if (planPill) {
      planPill.textContent = premium
        ? (state.status.subscription.plan_name || "Premium") + " Connected"
        : "Free Mode (No Login)";
    }

    if (creditsChip && creditsVal) {
      if (premium) {
        creditsChip.style.display = "inline-flex";
        creditsVal.textContent = String(
          (state.status.credits && state.status.credits.remaining) || 0
        );
      } else {
        creditsChip.style.display = "none";
      }
    }

    document.querySelectorAll("[data-lock-badge]").forEach(function (badge) {
      badge.style.display = premium ? "none" : "inline-block";
    });
  }

  function renderLockedFeature(featureName) {
    const upgradeUrl = esc(cfg.upgradeUrl || "http://localhost:5173/billing");
    return (
      '<div class="sp-locked-panel">' +
      '<div class="sp-lock-icon"><span class="dashicons dashicons-lock"></span></div>' +
      "<h2>" + esc(featureName) + " is a Premium AI Feature</h2>" +
      "<p>" + esc(UPGRADE_MESSAGE) + "</p>" +
      '<div style="display:flex;gap:10px;justify-content:center;flex-wrap:wrap;">' +
      '<a href="' + upgradeUrl + '" target="_blank" rel="noopener noreferrer" class="sp-btn sp-btn-primary">Upgrade to SEOPilot</a>' +
      '<button type="button" class="sp-btn sp-btn-secondary" data-jump-tab="connection">Connect API Key</button>' +
      "</div>" +
      "</div>"
    );
  }

  function downloadUrl(reportId, format) {
    return (
      (cfg.downloadBaseUrl || "") +
      "&report_id=" +
      encodeURIComponent(reportId) +
      "&format=" +
      encodeURIComponent(format || "html")
    );
  }

  function renderOverview() {
    const rep = state.latestReport;
    const premium = isPremium();
    const score = rep ? rep.score || 0 : "—";
    const pages = rep ? rep.pages_scanned || 0 : 0;
    const issues = rep && Array.isArray(rep.issues) ? rep.issues.length : 0;
    const planLabel = premium
      ? (state.status.subscription.plan_name || "Premium") + " Plan"
      : "Free Plugin (No Login)";

    return (
      '<div class="sp-stats-grid">' +
      '<div class="sp-stat-card"><span>SEO Score</span><strong>' + esc(score) + (rep ? "/100" : "") + "</strong><small>" + esc(rep ? rep.grade || "Audited" : "Run first analysis") + "</small></div>" +
      '<div class="sp-stat-card"><span>Pages Scanned</span><strong>' + esc(pages) + "</strong><small>Latest site crawl</small></div>" +
      '<div class="sp-stat-card"><span>Detected Issues</span><strong>' + esc(issues) + "</strong><small>Across scanned URLs</small></div>" +
      '<div class="sp-stat-card"><span>Active Plan</span><strong style="font-size:18px;">' + esc(planLabel) + "</strong><small>" + (premium ? "Credits: " + esc((state.status.credits && state.status.credits.remaining) || 0) : "Standard SEO enabled") + "</small></div>" +
      "</div>" +
      '<div class="sp-grid-2">' +
      '<div class="sp-card"><h3>Quick Start — Standard SEO Audit</h3><p class="sp-muted">Analyze your WordPress website immediately with zero account registration. View grouped SEO issues and export downloadable HTML, CSV, or JSON reports.</p><button type="button" class="sp-btn sp-btn-primary" data-action="run-analysis">Analyze ' + esc(cfg.siteUrl) + "</button></div>" +
      '<div class="sp-card"><h3>' + (premium ? "Premium AI Suite Active" : "Unlock AI-Powered SEO") + '</h3><p class="sp-muted">' + (premium ? "Your SEOPilot account is connected. Use AI Recommendations, AI SEO Optimization, and AI Content Suggestions directly inside WordPress." : esc(UPGRADE_MESSAGE)) + "</p>" +
      (premium
        ? '<button type="button" class="sp-btn sp-btn-primary" data-jump-tab="ai-recommendations">Open AI Recommendations</button>'
        : '<div style="display:flex;gap:8px;flex-wrap:wrap;"><a href="' + esc(cfg.upgradeUrl) + '" target="_blank" rel="noopener noreferrer" class="sp-btn sp-btn-primary">Upgrade to SEOPilot</a><button type="button" class="sp-btn sp-btn-secondary" data-jump-tab="connection">Connect API Key</button></div>') +
      "</div>" +
      "</div>"
    );
  }

  function renderAnalysis() {
    const premium = isPremium();
    const rep = state.latestReport;
    const maxPagesDefault = premium ? 25 : 5;
    let html =
      '<div class="sp-card"><h2>Run WordPress SEO Analysis</h2><p class="sp-muted">' +
      (premium
        ? "Premium mode active: expanded multi-page crawling enabled."
        : "Free mode active: no login required. Analyzes up to 5 pages per audit with full issue detection & downloadable reports.") +
      "</p>" +
      '<div class="sp-grid-2">' +
      '<div class="sp-form-row"><label>Target Website URL</label><input id="sp-analyze-url" class="sp-input" type="url" value="' + esc(cfg.siteUrl) + '" /></div>' +
      '<div class="sp-form-row"><label>Max Pages to Scan</label><input id="sp-analyze-max-pages" class="sp-input" type="number" min="1" max="' + (premium ? 100 : 5) + '" value="' + maxPagesDefault + '" /></div>' +
      "</div>" +
      '<button type="button" id="sp-start-analysis-btn" class="sp-btn sp-btn-primary" data-action="run-analysis">' + (state.busy ? "Analyzing..." : "Start SEO Analysis") + "</button>" +
      "</div>";

    if (rep) {
      const cs = rep.category_scores || {};
      html +=
        '<div class="sp-card"><h3>Latest Audit Summary (' + esc(rep.site_url) + ")</h3>" +
        '<p class="sp-muted">Score: <strong>' + esc(rep.score) + "/100</strong> (" + esc(rep.grade) + ") · Pages Scanned: <strong>" + esc(rep.pages_scanned) + "</strong> · Issues: <strong>" + esc((rep.issues || []).length) + "</strong></p>" +
        '<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:12px;">' +
        '<a class="sp-btn sp-btn-secondary" href="' + downloadUrl(rep.id, "html") + '">Download HTML Report</a>' +
        '<a class="sp-btn sp-btn-secondary" href="' + downloadUrl(rep.id, "csv") + '">Download CSV Issues</a>' +
        '<a class="sp-btn sp-btn-secondary" href="' + downloadUrl(rep.id, "json") + '">Download JSON</a>' +
        "</div>";
      const keys = Object.keys(cs);
      if (keys.length) {
        html += '<div class="sp-stats-grid" style="margin-top:16px;">';
        keys.forEach(function (k) {
          html += '<div class="sp-stat-card"><span>' + esc(k.replace("_", " ")) + "</span><strong>" + esc(cs[k]) + "/100</strong></div>";
        });
        html += "</div>";
      }
      html += "</div>";
    }
    return html;
  }

  function renderIssues() {
    const rep = state.latestReport;
    const issues = (rep && Array.isArray(rep.issues)) ? rep.issues : [];
    if (!issues.length) {
      return '<div class="sp-card"><h2>SEO Issues</h2><p class="sp-muted">No SEO issues loaded yet. Run an SEO Analysis to inspect your WordPress site.</p><button type="button" class="sp-btn sp-btn-primary" data-jump-tab="analysis">Go to SEO Analysis</button></div>';
    }
    let rows = "";
    issues.forEach(function (iss) {
      const sev = String(iss.severity || "Low");
      const cls = "sp-badge-" + sev.toLowerCase();
      rows +=
        "<tr>" +
        "<td><strong>" + esc(iss.title) + "</strong><br><small class=\"sp-muted\">" + esc(iss.explanation || iss.description || "") + "</small></td>" +
        "<td>" + esc(iss.category || "") + "</td>" +
        '<td><span class="sp-badge ' + cls + '">' + esc(sev) + "</span></td>" +
        "<td>" + esc(iss.affected_pages_count || iss.affected_count || 1) + "</td>" +
        "<td>" + esc(iss.suggested_fix || "") + "</td>" +
        "</tr>";
    });
    return (
      '<div class="sp-card"><h2>Detected SEO Issues (' + issues.length + ")</h2>" +
      '<table class="sp-table"><thead><tr><th>Issue</th><th>Category</th><th>Severity</th><th>Pages</th><th>Recommended Fix</th></tr></thead><tbody>' +
      rows +
      "</tbody></table></div>"
    );
  }

  function renderReports() {
    const list = state.reports || [];
    if (!list.length) {
      return '<div class="sp-card"><h2>SEO Reports</h2><p class="sp-muted">No reports generated yet. Run your first SEO analysis to generate downloadable reports.</p><button type="button" class="sp-btn sp-btn-primary" data-action="run-analysis">Run SEO Analysis</button></div>';
    }
    let rows = "";
    list.forEach(function (r) {
      const dt = r.created_at ? new Date(r.created_at).toLocaleString() : "Recent";
      rows +=
        "<tr>" +
        "<td>" + esc(dt) + "</td>" +
        "<td>" + esc(r.site_url) + "</td>" +
        "<td><strong>" + esc(r.score) + "/100</strong> (" + esc(r.grade) + ")</td>" +
        "<td>" + esc(r.pages_scanned || 0) + "</td>" +
        "<td>" + esc((r.issues || []).length) + "</td>" +
        '<td><a class="sp-btn sp-btn-secondary" href="' + downloadUrl(r.id, "html") + '">HTML</a> <a class="sp-btn sp-btn-secondary" href="' + downloadUrl(r.id, "csv") + '">CSV</a> <a class="sp-btn sp-btn-secondary" href="' + downloadUrl(r.id, "json") + '">JSON</a></td>' +
        "</tr>";
    });
    return (
      '<div class="sp-card"><div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;"><h2>Generated SEO Reports</h2><button type="button" class="sp-btn sp-btn-secondary" data-action="refresh-reports">Refresh Reports</button></div>' +
      '<table class="sp-table"><thead><tr><th>Date</th><th>Website</th><th>Score</th><th>Pages</th><th>Issues</th><th>Download</th></tr></thead><tbody>' +
      rows +
      "</tbody></table></div>"
    );
  }

  function renderAiRecommendations() {
    if (!isPremium()) {
      return renderLockedFeature("AI Recommendations");
    }
    const cost = (state.status.credit_costs && state.status.credit_costs.wordpress_ai_recommendations) || 5;
    let html =
      '<div class="sp-card"><div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;"><div><h2>AI SEO Recommendations (Gemini)</h2><p class="sp-muted">Generate prioritized, site-specific SEO action plans from your latest audit. Cost: <strong>' + esc(cost) + ' credits</strong>.</p></div>' +
      '<button type="button" class="sp-btn sp-btn-primary" data-action="run-ai-recommendations">' + (state.busy ? "Generating..." : "Generate AI Recommendations") + "</button></div></div>";

    if (state.aiRecommendations.length) {
      state.aiRecommendations.forEach(function (rec, idx) {
        html +=
          '<div class="sp-card"><h3>' + (idx + 1) + ". " + esc(rec.title || rec.issue || "Recommendation") + "</h3>" +
          '<p class="sp-muted">' + esc(rec.recommendation || rec.description || rec.details || "") + "</p>" +
          (rec.impact ? '<span class="sp-badge sp-badge-success">Impact: ' + esc(rec.impact) + "</span>" : "") +
          "</div>";
      });
    }
    return html;
  }

  function renderAiTools() {
    if (!isPremium()) {
      return renderLockedFeature("AI SEO Tools");
    }
    const optCost = (state.status.credit_costs && state.status.credit_costs.wordpress_ai_optimization) || 8;
    const contentCost = (state.status.credit_costs && state.status.credit_costs.wordpress_ai_content_suggestions) || 6;

    let html =
      '<div class="sp-grid-2">' +
      '<div class="sp-card"><h2>AI SEO Optimization</h2><p class="sp-muted">Generate optimized title tags, meta descriptions, H1, JSON-LD schema, and WordPress fixes. Cost: <strong>' + esc(optCost) + " credits</strong>.</p>" +
      '<div class="sp-form-row"><label>Page URL</label><input id="sp-opt-url" class="sp-input" value="' + esc(cfg.siteUrl) + '" /></div>' +
      '<div class="sp-form-row"><label>Current Title</label><input id="sp-opt-title" class="sp-input" value="' + esc(cfg.siteName) + '" /></div>' +
      '<div class="sp-form-row"><label>Focus Keyword</label><input id="sp-opt-keyword" class="sp-input" placeholder="e.g. WordPress SEO plugin" /></div>' +
      '<div class="sp-form-row"><label>Page Content Excerpt</label><textarea id="sp-opt-content" class="sp-textarea" rows="3" placeholder="Paste key page text..."></textarea></div>' +
      '<button type="button" class="sp-btn sp-btn-primary" data-action="run-ai-optimization">Run AI Optimization</button>' +
      "</div>" +
      '<div class="sp-card"><h2>AI Content Suggestions</h2><p class="sp-muted">Generate target keywords, H2 outlines, FAQ ideas, and internal linking advice. Cost: <strong>' + esc(contentCost) + " credits</strong>.</p>" +
      '<div class="sp-form-row"><label>Topic / Post Title</label><input id="sp-content-topic" class="sp-input" placeholder="e.g. Complete Guide to Technical SEO" /></div>' +
      '<div class="sp-form-row"><label>Target Audience</label><input id="sp-content-audience" class="sp-input" placeholder="e.g. Small business owners" /></div>' +
      '<div class="sp-form-row"><label>Existing Content (optional)</label><textarea id="sp-content-body" class="sp-textarea" rows="3" placeholder="Paste draft content..."></textarea></div>' +
      '<button type="button" class="sp-btn sp-btn-primary" data-action="run-ai-content">Generate Content Ideas</button>' +
      "</div>" +
      "</div>";

    if (state.aiOptimization) {
      const o = state.aiOptimization;
      html +=
        '<div class="sp-card"><h3>AI Optimization Output</h3>' +
        "<p><strong>Optimized Title:</strong> " + esc(o.optimized_title) + "</p>" +
        "<p><strong>Optimized Meta Description:</strong> " + esc(o.optimized_meta_description) + "</p>" +
        "<p><strong>Recommended H1:</strong> " + esc(o.recommended_h1) + "</p>" +
        "<p><strong>Recommended Slug:</strong> /" + esc(o.recommended_slug) + "</p>" +
        (o.schema_json_ld ? '<div class="sp-code-box">' + esc(o.schema_json_ld) + "</div>" : "") +
        "</div>";
    }

    if (state.aiContent) {
      const c = state.aiContent;
      html +=
        '<div class="sp-card"><h3>AI Content Suggestions Output</h3>' +
        "<p><strong>Primary Keywords:</strong> " + esc((c.primary_keywords || []).join(", ")) + "</p>" +
        "<p><strong>Long-Tail Keywords:</strong> " + esc((c.long_tail_keywords || []).join(", ")) + "</p>" +
        "<p><strong>Suggested Headings:</strong> " + esc((c.suggested_headings || []).join(" · ")) + "</p>" +
        "</div>";
    }
    return html;
  }

  function renderCredits() {
    if (!isPremium()) {
      return renderLockedFeature("Credits & AI Usage History");
    }
    const bal = (state.creditData && state.creditData.balance) || {
      initial_credits: (state.status.credits && state.status.credits.initial) || 0,
      used_credits: (state.status.credits && state.status.credits.used) || 0,
      remaining_credits: (state.status.credits && state.status.credits.remaining) || 0,
    };
    const history = (state.creditData && state.creditData.history) || [];

    let rows = "";
    history.forEach(function (tx) {
      rows +=
        "<tr>" +
        "<td>" + esc(tx.created_at ? new Date(tx.created_at).toLocaleString() : "") + "</td>" +
        "<td>" + esc(tx.operation_name) + "</td>" +
        "<td>" + esc(tx.credits_before) + "</td>" +
        "<td>" + esc(tx.credits_deducted) + "</td>" +
        "<td><strong>" + esc(tx.credits_after) + "</strong></td>" +
        '<td><span class="sp-badge sp-badge-success">' + esc(tx.status) + "</span></td>" +
        "</tr>";
    });

    return (
      '<div class="sp-stats-grid">' +
      '<div class="sp-stat-card"><span>Subscription Plan</span><strong style="font-size:20px;">' + esc(state.status.subscription.plan_name) + "</strong></div>" +
      '<div class="sp-stat-card"><span>Initial Credits</span><strong>' + esc(bal.initial_credits) + "</strong></div>" +
      '<div class="sp-stat-card"><span>Used Credits</span><strong>' + esc(bal.used_credits) + "</strong></div>" +
      '<div class="sp-stat-card"><span>Remaining Credits</span><strong style="color:#5856e8;">' + esc(bal.remaining_credits) + "</strong></div>" +
      "</div>" +
      '<div class="sp-card"><div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;"><h3>Credit Usage History</h3><button type="button" class="sp-btn sp-btn-secondary" data-action="refresh-credits">Refresh</button></div>' +
      (history.length
        ? '<table class="sp-table"><thead><tr><th>Date</th><th>Operation</th><th>Before</th><th>Deducted</th><th>After</th><th>Status</th></tr></thead><tbody>' + rows + "</tbody></table>"
        : '<p class="sp-muted">No AI credit transactions recorded yet.</p>') +
      "</div>"
    );
  }

  function renderConnection() {
    const premium = isPremium();
    return (
      '<div class="sp-card"><h2>Connect SEOPilot Account (Optional for Premium AI)</h2>' +
      '<p class="sp-muted">Free users can run Standard SEO Analysis and download reports without connecting an account. Connect your SEOPilot API key from a Professional or Business plan to unlock AI features.</p>' +
      (premium
        ? '<div class="sp-notice success" style="margin:12px 0 18px;">Connected as <strong>' + esc(state.status.account && state.status.account.email) + "</strong> · Plan: <strong>" + esc(state.status.subscription.plan_name) + "</strong> · Remaining Credits: <strong>" + esc(state.status.credits.remaining) + "</strong> · Stored Key: <code>" + esc(state.maskedApiKey) + "</code></div>" +
          '<div style="display:flex;gap:10px;"><button type="button" class="sp-btn sp-btn-secondary" data-action="refresh-status">Verify Subscription Status</button><button type="button" class="sp-btn sp-btn-danger" data-action="disconnect-account">Disconnect Account</button></div>'
        : '<div class="sp-form-row"><label>SEOPilot API Key</label><input id="sp-api-key-input" class="sp-input" type="password" placeholder="sp_live_..." autocomplete="off" /></div>' +
          '<div style="display:flex;gap:10px;flex-wrap:wrap;"><button type="button" class="sp-btn sp-btn-primary" data-action="connect-account">Connect SEOPilot Account</button>' +
          '<a href="' + esc(cfg.webUrl + "/api-keys") + '" target="_blank" rel="noopener noreferrer" class="sp-btn sp-btn-secondary">Generate API Key on SEOPilot</a>' +
          '<a href="' + esc(cfg.upgradeUrl) + '" target="_blank" rel="noopener noreferrer" class="sp-btn sp-btn-secondary">Upgrade to SEOPilot</a></div>') +
      "</div>"
    );
  }

  function renderSettings() {
    return (
      '<div class="sp-card"><h2>Plugin Settings</h2>' +
      '<p class="sp-muted">Configure your SEOPilot FastAPI backend endpoint and SaaS portal URL. Your main SEOPilot password is never stored in WordPress.</p>' +
      '<div class="sp-form-row"><label>SEOPilot FastAPI Backend URL</label><input id="sp-setting-api-url" class="sp-input" type="url" value="' + esc(cfg.apiBaseUrl) + '" /></div>' +
      '<div class="sp-form-row"><label>SEOPilot Website URL (Upgrade Link)</label><input id="sp-setting-web-url" class="sp-input" type="url" value="' + esc(cfg.webUrl) + '" /></div>' +
      '<button type="button" class="sp-btn sp-btn-primary" data-action="save-settings">Save Settings</button>' +
      "</div>"
    );
  }

  const TAB_TITLES = {
    overview: ["Overview", "Monitor SEO health, issues, reports, and SEOPilot plan status."],
    analysis: ["SEO Analysis", "Run Standard or Premium SEO audits directly from WordPress."],
    issues: ["SEO Issues", "Review prioritized on-page, technical, link, and image SEO issues."],
    reports: ["Reports", "Download SEO audit reports in HTML, CSV, or JSON formats."],
    "ai-recommendations": ["AI Recommendations", "Gemini-powered actionable SEO recommendations."],
    "ai-tools": ["AI Tools", "AI SEO Optimization & AI Content Suggestions powered by SEOPilot."],
    credits: ["Credits", "View remaining AI credits and full transaction history."],
    connection: ["Account Connection", "Connect or manage your SEOPilot Premium API key."],
    settings: ["Settings", "Configure SEOPilot backend connection settings."],
  };

  function render() {
    updateChrome();
    const titleEl = document.getElementById("sp-page-title");
    const subEl = document.getElementById("sp-page-subtitle");
    const contentEl = document.getElementById("sp-tab-content");

    const meta = TAB_TITLES[state.activeTab] || TAB_TITLES.overview;
    if (titleEl) titleEl.textContent = meta[0];
    if (subEl) subEl.textContent = meta[1];

    document.querySelectorAll(".sp-nav-item").forEach(function (btn) {
      btn.classList.toggle("active", btn.getAttribute("data-tab") === state.activeTab);
    });

    if (!contentEl) return;
    switch (state.activeTab) {
      case "overview":
        contentEl.innerHTML = renderOverview();
        break;
      case "analysis":
        contentEl.innerHTML = renderAnalysis();
        break;
      case "issues":
        contentEl.innerHTML = renderIssues();
        break;
      case "reports":
        contentEl.innerHTML = renderReports();
        break;
      case "ai-recommendations":
        contentEl.innerHTML = renderAiRecommendations();
        break;
      case "ai-tools":
        contentEl.innerHTML = renderAiTools();
        break;
      case "credits":
        contentEl.innerHTML = renderCredits();
        break;
      case "connection":
        contentEl.innerHTML = renderConnection();
        break;
      case "settings":
        contentEl.innerHTML = renderSettings();
        break;
    }
  }

  async function handleAction(action) {
    if (state.busy) return;
    showNotice("", "info");

    try {
      if (action === "run-analysis") {
        state.busy = true;
        showNotice("Running SEO analysis... Please wait.", "info");
        render();
        const urlInput = document.getElementById("sp-analyze-url");
        const maxInput = document.getElementById("sp-analyze-max-pages");
        const data = await wpAjax("seopilot_analyze", {
          site_url: (urlInput && urlInput.value) || cfg.siteUrl,
          max_pages: (maxInput && maxInput.value) || (isPremium() ? 25 : 5),
        });
        if (data.report) {
          state.latestReport = data.report;
          state.reports = [data.report].concat(state.reports.filter(function (r) { return r.id !== data.report.id; }));
        }
        showNotice(data.message || "SEO analysis completed.", "success");
        state.activeTab = "analysis";
      } else if (action === "refresh-reports") {
        const data = await wpAjax("seopilot_reports", {});
        state.reports = data.reports || [];
        if (state.reports.length) state.latestReport = state.reports[0];
        showNotice("Reports refreshed.", "success");
      } else if (action === "connect-account") {
        const input = document.getElementById("sp-api-key-input");
        const key = input ? input.value.trim() : "";
        if (!key) throw new Error("Please paste your SEOPilot API key.");
        state.busy = true;
        const data = await wpAjax("seopilot_connect", { api_key: key });
        state.status = data.status;
        state.hasApiKey = data.hasApiKey;
        state.maskedApiKey = data.maskedApiKey;
        showNotice((data.connection && data.connection.message) || "SEOPilot account connected!", "success");
      } else if (action === "disconnect-account") {
        const data = await wpAjax("seopilot_disconnect", {});
        state.status = data.status;
        state.hasApiKey = false;
        state.maskedApiKey = "";
        state.creditData = null;
        showNotice("Account disconnected. Free SEO tools remain active.", "info");
      } else if (action === "refresh-status") {
        const data = await wpAjax("seopilot_status", {});
        state.status = data.status;
        showNotice("Subscription status verified with SEOPilot backend.", "success");
      } else if (action === "run-ai-recommendations") {
        state.busy = true;
        render();
        const data = await wpAjax("seopilot_ai_recommendations", {
          site_url: cfg.siteUrl,
          report_id: (state.latestReport && state.latestReport.id) || "",
          issues: (state.latestReport && state.latestReport.issues) || [],
        });
        state.aiRecommendations = data.recommendations || [];
        if (typeof data.credits_remaining === "number" && state.status.credits) {
          state.status.credits.remaining = data.credits_remaining;
        }
        showNotice("AI recommendations generated (" + (data.credits_deducted || 0) + " credits used).", "success");
      } else if (action === "run-ai-optimization") {
        state.busy = true;
        showNotice("Generating AI SEO Optimization...", "info");
        const data = await wpAjax("seopilot_ai_optimization", {
          site_url: cfg.siteUrl,
          page_url: (document.getElementById("sp-opt-url") || {}).value || cfg.siteUrl,
          current_title: (document.getElementById("sp-opt-title") || {}).value || "",
          focus_keyword: (document.getElementById("sp-opt-keyword") || {}).value || "",
          content_excerpt: (document.getElementById("sp-opt-content") || {}).value || "",
        });
        state.aiOptimization = data.optimization || null;
        if (typeof data.credits_remaining === "number" && state.status.credits) {
          state.status.credits.remaining = data.credits_remaining;
        }
        showNotice("AI SEO optimization completed (" + (data.credits_deducted || 0) + " credits used).", "success");
      } else if (action === "run-ai-content") {
        state.busy = true;
        showNotice("Generating AI Content Suggestions...", "info");
        const data = await wpAjax("seopilot_ai_content", {
          site_url: cfg.siteUrl,
          topic: (document.getElementById("sp-content-topic") || {}).value || "",
          target_audience: (document.getElementById("sp-content-audience") || {}).value || "",
          current_content: (document.getElementById("sp-content-body") || {}).value || "",
        });
        state.aiContent = data.suggestions || null;
        if (typeof data.credits_remaining === "number" && state.status.credits) {
          state.status.credits.remaining = data.credits_remaining;
        }
        showNotice("AI content suggestions generated (" + (data.credits_deducted || 0) + " credits used).", "success");
      } else if (action === "refresh-credits") {
        const data = await wpAjax("seopilot_credits", {});
        state.creditData = data;
        if (data.balance && state.status.credits) {
          state.status.credits.remaining = data.balance.remaining_credits;
        }
        showNotice("Credit balance & history updated.", "success");
      } else if (action === "save-settings") {
        const apiUrl = (document.getElementById("sp-setting-api-url") || {}).value || "";
        const webUrl = (document.getElementById("sp-setting-web-url") || {}).value || "";
        const data = await wpAjax("seopilot_save_settings", { api_url: apiUrl, web_url: webUrl });
        cfg.apiBaseUrl = data.apiBaseUrl;
        cfg.webUrl = data.webUrl;
        cfg.upgradeUrl = data.webUrl + "/billing";
        showNotice(data.message || "Settings saved.", "success");
      }
    } catch (err) {
      showNotice(err.message || "Operation failed.", "error");
    } finally {
      state.busy = false;
      render();
    }
  }

  document.addEventListener("click", function (e) {
    const navBtn = e.target.closest("[data-tab]");
    if (navBtn) {
      state.activeTab = navBtn.getAttribute("data-tab");
      showNotice("", "info");
      render();
      if (state.activeTab === "credits" && isPremium() && !state.creditData) {
        handleAction("refresh-credits");
      }
      return;
    }

    const jumpBtn = e.target.closest("[data-jump-tab]");
    if (jumpBtn) {
      state.activeTab = jumpBtn.getAttribute("data-jump-tab");
      render();
      return;
    }

    const actBtn = e.target.closest("[data-action]");
    if (actBtn) {
      handleAction(actBtn.getAttribute("data-action"));
      return;
    }

    if (e.target && e.target.id === "sp-quick-analyze-btn") {
      handleAction("run-analysis");
    }
  });

  render();
})();
