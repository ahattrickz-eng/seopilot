import { useMemo, useState } from "react";
import {
  AlertCircle,
  ExternalLink,
  Globe,
  Link2,
  MapPin,
  RefreshCw,
  Share2,
  ShieldAlert,
  Star,
  Users,
} from "lucide-react";

import IssueTable from "./IssueTable";

const SEVERITY_LEVELS = ["All", "Critical", "High", "Medium", "Low", "Info"];

function formatTimestamp(iso) {
  if (!iso) return "Not yet checked";
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return String(iso);
  }
}

function MetricBox({ label, value, available = true, subtext = "" }) {
  const showVal = available && value !== null && value !== undefined && value !== "";
  return (
    <div className="cat-score-box">
      <div className="d-flex justify-content-between align-items-center mb-1">
        <span>{label}</span>
        {!showVal && (
          <span className="badge text-bg-light border text-muted" style={{ fontSize: 10 }}>
            Unavailable
          </span>
        )}
      </div>
      <strong style={{ fontSize: 20, color: showVal ? "#172033" : "#94a3b8" }}>
        {showVal ? value : "—"}
      </strong>
      {subtext && <small className="d-block text-muted mt-1" style={{ fontSize: 11 }}>{subtext}</small>}
    </div>
  );
}

export default function OffPageSeoTab({
  offPage,
  refreshing,
  onRefresh,
}) {
  const [competitorInput, setCompetitorInput] = useState(
    (offPage?.competitor_comparison?.requested_competitors || []).join(", ")
  );
  const [severityFilter, setSeverityFilter] = useState("All");

  const issues = useMemo(
    () => (Array.isArray(offPage?.issues) ? offPage.issues : []),
    [offPage]
  );

  const visibleIssues = useMemo(() => {
    if (severityFilter === "All") return issues;
    return issues.filter((i) => i.severity === severityFilter);
  }, [issues, severityFilter]);

  const counts = useMemo(
    () => ({
      All: issues.length,
      Critical: issues.filter((i) => i.severity === "Critical").length,
      High: issues.filter((i) => i.severity === "High").length,
      Medium: issues.filter((i) => i.severity === "Medium").length,
      Low: issues.filter((i) => i.severity === "Low").length,
      Info: issues.filter((i) => i.severity === "Info").length,
    }),
    [issues]
  );

  const handleCompareSubmit = (e) => {
    e.preventDefault();
    const list = competitorInput
      .split(/[,\n]+/)
      .map((s) => s.trim())
      .filter(Boolean)
      .slice(0, 5);
    onRefresh(list);
  };

  if (!offPage || Object.keys(offPage).length === 0) {
    return (
      <section className="content-panel mt-3">
        <div className="empty-state">
          <strong>No Off-Page SEO snapshot yet</strong>
          <p className="mb-3">
            Run an SEO analysis or refresh Off-Page data to inspect backlinks, authority,
            social profiles, brand mentions, and local citations.
          </p>
          <button
            type="button"
            className="btn btn-sm btn-primary"
            disabled={refreshing}
            onClick={() => onRefresh([])}
          >
            <RefreshCw size={14} />
            {refreshing ? "Checking Off-Page Signals..." : "Run Off-Page Check"}
          </button>
        </div>
      </section>
    );
  }

  const backlinks = offPage.backlinks || {};
  const authority = offPage.authority || {};
  const anchors = offPage.anchor_distribution || {};
  const newLost = offPage.new_lost_backlinks || {};
  const competitors = offPage.competitor_comparison || {};
  const social = offPage.social_and_brand || {};
  const local = offPage.local_citations || {};
  const domainSignals = offPage.domain_signals || {};
  const mentions = social.brand_mentions || {};
  const shares = social.social_shares || {};
  const reviews = local.reviews || {};
  const connected = offPage.connected_providers || [];

  return (
    <div className="d-grid gap-4 mt-3">
      {/* Off-Page Summary, Score & Data Source Attribution */}
      <section className="content-panel">
        <div className="panel-heading flex-wrap gap-3">
          <div>
            <h5>Off-Page SEO overview</h5>
            <p>
              Domain: <strong>{offPage.domain || "—"}</strong> · Last updated:{" "}
              <strong>{formatTimestamp(offPage.last_updated)}</strong>
            </p>
          </div>
          <button
            type="button"
            className="btn btn-sm btn-outline-primary px-3 py-2"
            disabled={refreshing}
            onClick={() => onRefresh(competitors.requested_competitors || [])}
          >
            <RefreshCw size={14} />
            {refreshing ? "Refreshing..." : "Refresh Off-Page Data"}
          </button>
        </div>

        <div className="row g-3 align-items-stretch">
          <div className="col-md-4">
            <div className="cat-score-box h-100 d-flex flex-column justify-content-center">
              <span>Off-Page SEO Score</span>
              {offPage.score !== null && offPage.score !== undefined ? (
                <div className="mt-1">
                  <strong style={{ fontSize: 30, color: "#5856e8" }}>
                    {offPage.score}/100
                  </strong>
                  <span className="badge text-bg-light border ms-2">
                    {offPage.grade}
                  </span>
                </div>
              ) : (
                <div className="mt-1">
                  <strong style={{ fontSize: 20, color: "#64748b" }}>
                    Unavailable
                  </strong>
                  <span className="badge text-bg-warning ms-2">
                    External API Required
                  </span>
                </div>
              )}
              <small className="text-muted mt-2" style={{ fontSize: 11.5 }}>
                {offPage.score_note}
              </small>
            </div>
          </div>

          <div className="col-md-8">
            <div className="cat-score-box h-100">
              <span className="d-block mb-2">Active Data Sources &amp; Live Domain Signals</span>
              <div className="d-flex flex-wrap gap-2 mb-3">
                {connected.length > 0 ? (
                  connected.map((prov) => (
                    <span key={prov} className="badge text-bg-light border text-dark p-2">
                      {prov}
                    </span>
                  ))
                ) : (
                  <span className="badge text-bg-light border text-muted p-2">
                    No external Off-Page APIs connected
                  </span>
                )}
              </div>
              <div className="small text-muted d-flex flex-wrap gap-3">
                <span>
                  <Globe size={13} className="me-1" />
                  Hosting IP(s):{" "}
                  <strong>
                    {(domainSignals.hosting_ips || []).length > 0
                      ? domainSignals.hosting_ips.join(", ")
                      : "Unavailable"}
                  </strong>
                </span>
                <span>
                  HTTPS: <strong>{domainSignals.is_https ? "Yes" : "No"}</strong>
                </span>
              </div>
            </div>
          </div>
        </div>

        {!backlinks.available && !authority.available && (
          <div className="alert alert-light border mt-3 mb-0 d-flex align-items-start gap-2 small">
            <AlertCircle size={16} className="text-warning flex-shrink-0 mt-1" />
            <div>
              <strong>External backlink &amp; authority APIs are not connected yet.</strong>{" "}
              To keep results 100% accurate with zero invented numbers, backlink counts,
              referring domains/IPs, DA/PA, spam score, anchor distribution, and new/lost
              trends are marked <em>Unavailable</em>. Add credentials for{" "}
              <code>OPENPAGERANK_API_KEY</code> (free), <code>DATAFORSEO_LOGIN</code> /{" "}
              <code>DATAFORSEO_PASSWORD</code>, <code>MOZ_ACCESS_ID</code> /{" "}
              <code>MOZ_SECRET_KEY</code>, or <code>GOOGLE_PLACES_API_KEY</code> in{" "}
              <code>backend/.env</code> and restart FastAPI to unlock live external metrics.
            </div>
          </div>
        )}
      </section>

      {/* Backlink Profile, Quality, Spam & New/Lost */}
      <section className="content-panel">
        <div className="panel-heading flex-wrap gap-2">
          <div>
            <h5>
              <Link2 size={16} className="me-2 text-primary" />
              Backlink profile &amp; quality
            </h5>
            <p>
              Source: {backlinks.data_source || "Not connected"} · Updated:{" "}
              {formatTimestamp(backlinks.last_updated)}
            </p>
          </div>
        </div>

        <div className="cat-scores-grid">
          <MetricBox
            label="Total Backlinks"
            value={backlinks.total_backlinks?.toLocaleString?.() ?? backlinks.total_backlinks}
            available={backlinks.available}
          />
          <MetricBox
            label="Referring Domains"
            value={backlinks.referring_domains?.toLocaleString?.() ?? backlinks.referring_domains}
            available={backlinks.available}
          />
          <MetricBox
            label="Referring IPs"
            value={backlinks.referring_ips?.toLocaleString?.() ?? backlinks.referring_ips}
            available={backlinks.available && backlinks.referring_ips !== null}
          />
          <MetricBox
            label="Dofollow / Nofollow"
            value={
              backlinks.dofollow_backlinks != null && backlinks.nofollow_backlinks != null
                ? `${backlinks.dofollow_backlinks} / ${backlinks.nofollow_backlinks}`
                : null
            }
            available={backlinks.available && backlinks.dofollow_backlinks != null}
            subtext={
              backlinks.dofollow_ratio_pct != null
                ? `${backlinks.dofollow_ratio_pct}% dofollow`
                : ""
            }
          />
          <MetricBox
            label="Backlink Spam Score"
            value={backlinks.spam_score != null ? `${backlinks.spam_score}/100` : null}
            available={backlinks.available && backlinks.spam_score != null}
          />
          <MetricBox
            label="New Backlinks"
            value={newLost.new_backlinks}
            available={newLost.available}
            subtext={newLost.available ? newLost.data_source : "Requires Backlinks API"}
          />
          <MetricBox
            label="Lost Backlinks"
            value={newLost.lost_backlinks}
            available={newLost.available}
            subtext={newLost.available ? newLost.data_source : "Requires Backlinks API"}
          />
          <MetricBox
            label="Broken Backlinks"
            value={backlinks.broken_backlinks}
            available={backlinks.available && backlinks.broken_backlinks != null}
          />
        </div>
      </section>

      {/* Domain & Page Authority */}
      <section className="content-panel">
        <div className="panel-heading flex-wrap gap-2">
          <div>
            <h5>
              <ShieldAlert size={16} className="me-2 text-primary" />
              Domain &amp; page authority
            </h5>
            <p>
              Source: {authority.data_source || "Not connected"} · Updated:{" "}
              {formatTimestamp(authority.last_updated)}
            </p>
          </div>
        </div>

        <div className="cat-scores-grid">
          <MetricBox
            label="Domain Authority (Moz)"
            value={authority.domain_authority != null ? `${authority.domain_authority}/100` : null}
            available={authority.domain_authority != null}
          />
          <MetricBox
            label="Page Authority (Moz)"
            value={authority.page_authority != null ? `${authority.page_authority}/100` : null}
            available={authority.page_authority != null}
          />
          <MetricBox
            label="OpenPageRank (0–10)"
            value={authority.open_page_rank}
            available={authority.open_page_rank != null}
            subtext={authority.global_rank ? `Global Rank #${authority.global_rank}` : ""}
          />
          <MetricBox
            label="Domain Rank (DataForSEO)"
            value={authority.dataforseo_rank}
            available={authority.dataforseo_rank != null}
          />
        </div>
      </section>

      {/* Anchor Text Distribution & Competitor Comparison */}
      <div className="row g-4">
        <div className="col-lg-6">
          <section className="content-panel h-100">
            <div className="panel-heading">
              <div>
                <h5>Anchor text distribution</h5>
                <p>
                  Source: {anchors.data_source || "Not connected"} · Updated:{" "}
                  {formatTimestamp(anchors.last_updated)}
                </p>
              </div>
            </div>

            {anchors.available && (anchors.items || []).length > 0 ? (
              <div className="table-responsive">
                <table className="table table-sm align-middle issue-table mb-0">
                  <thead>
                    <tr>
                      <th>Anchor Text</th>
                      <th>Backlinks</th>
                      <th>Domains</th>
                      <th>Share</th>
                    </tr>
                  </thead>
                  <tbody>
                    {anchors.items.map((a, idx) => (
                      <tr key={`${a.anchor}-${idx}`}>
                        <td className="fw-semibold">{a.anchor}</td>
                        <td>{a.backlinks}</td>
                        <td>{a.referring_domains}</td>
                        <td>{a.share_pct}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="empty-state py-4">
                <strong>Anchor distribution unavailable</strong>
                <p>Connect DataForSEO Backlinks API credentials to inspect inbound anchor texts.</p>
              </div>
            )}
          </section>
        </div>

        <div className="col-lg-6">
          <section className="content-panel h-100">
            <div className="panel-heading">
              <div>
                <h5>
                  <Users size={15} className="me-1 text-primary" />
                  Competitor backlink comparison
                </h5>
                <p>
                  Source: {competitors.data_source || "Not connected"} · Updated:{" "}
                  {formatTimestamp(competitors.last_updated)}
                </p>
              </div>
            </div>

            <form className="d-flex gap-2 mb-3" onSubmit={handleCompareSubmit}>
              <input
                type="text"
                className="form-control form-control-sm"
                placeholder="Enter competitor domains (e.g. competitor1.com, competitor2.com)"
                value={competitorInput}
                onChange={(e) => setCompetitorInput(e.target.value)}
              />
              <button
                type="submit"
                className="btn btn-sm btn-primary text-nowrap"
                disabled={refreshing}
              >
                Compare
              </button>
            </form>

            {(competitors.items || []).length > 0 ? (
              <div className="table-responsive">
                <table className="table table-sm align-middle issue-table mb-0">
                  <thead>
                    <tr>
                      <th>Competitor</th>
                      <th>Backlinks</th>
                      <th>Ref. Domains</th>
                      <th>Rank / OPR</th>
                    </tr>
                  </thead>
                  <tbody>
                    {competitors.items.map((c, idx) => (
                      <tr key={`${c.domain}-${idx}`}>
                        <td className="fw-semibold">{c.domain}</td>
                        <td>{c.total_backlinks ?? "Unavailable"}</td>
                        <td>{c.referring_domains ?? "Unavailable"}</td>
                        <td>{c.domain_rank ?? c.open_page_rank ?? "Unavailable"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="empty-state py-4">
                <strong>No competitors compared yet</strong>
                <p>
                  Enter up to 5 competitor domains above. Live comparison activates automatically
                  when DataForSEO, Moz, or OpenPageRank API is configured.
                </p>
              </div>
            )}
          </section>
        </div>
      </div>

      {/* Social Profiles, Social Shares & Brand Mentions */}
      <div className="row g-4">
        <div className="col-lg-6">
          <section className="content-panel h-100">
            <div className="panel-heading">
              <div>
                <h5>
                  <Share2 size={15} className="me-1 text-primary" />
                  Social profiles &amp; shares
                </h5>
                <p>Source: {social.profiles_data_source || "Crawled website HTML"}</p>
              </div>
            </div>

            <div className="mb-3">
              <MetricBox
                label="Social Share Counts"
                value={shares.total_shares}
                available={shares.available}
                subtext={shares.data_source}
              />
            </div>

            {(social.profiles || []).length > 0 ? (
              <div className="d-grid gap-2">
                {social.profiles.map((p, idx) => (
                  <div
                    key={`${p.url}-${idx}`}
                    className="d-flex align-items-center justify-content-between gap-2 p-2 rounded border bg-light"
                  >
                    <div className="text-truncate" style={{ minWidth: 0 }}>
                      <strong className="small d-block">{p.platform}</strong>
                      <a
                        href={p.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="small text-break"
                      >
                        {p.url} <ExternalLink size={11} />
                      </a>
                    </div>
                    <span
                      className={`badge ${
                        p.is_broken
                          ? "text-bg-danger"
                          : p.status_code && p.status_code < 400
                          ? "text-bg-success"
                          : "text-bg-secondary"
                      }`}
                    >
                      {p.status_label}
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <div className="small text-muted">
                No official social media links were discovered across the crawled pages.
              </div>
            )}
          </section>
        </div>

        <div className="col-lg-6">
          <section className="content-panel h-100">
            <div className="panel-heading">
              <div>
                <h5>Brand mentions</h5>
                <p>
                  Source: {mentions.data_source || "Not connected"} · Updated:{" "}
                  {formatTimestamp(mentions.last_updated)}
                </p>
              </div>
            </div>

            <div className="mb-3">
              <MetricBox
                label="Public Mentions Found (HN / Wikipedia)"
                value={mentions.total_public_mentions}
                available={mentions.available}
                subtext={
                  mentions.available
                    ? `Hacker News: ${mentions.hacker_news_hits ?? 0} · Wikipedia: ${mentions.wikipedia_hits ?? 0}`
                    : "Public endpoints unavailable"
                }
              />
            </div>

            {(mentions.samples || []).length > 0 ? (
              <ul className="mb-0 ps-3 small">
                {mentions.samples.map((m, idx) => (
                  <li key={`${m.url}-${idx}`} className="mb-2">
                    <span className="badge text-bg-light border me-2">{m.source}</span>
                    {m.url ? (
                      <a href={m.url} target="_blank" rel="noopener noreferrer">
                        {m.title} <ExternalLink size={11} />
                      </a>
                    ) : (
                      <span>{m.title}</span>
                    )}
                  </li>
                ))}
              </ul>
            ) : (
              <div className="small text-muted">
                0 public mentions found in Hacker News / Wikipedia for{" "}
                <strong>{offPage.domain}</strong>. Full web-wide mention monitoring requires
                SerpAPI or Brand24.
              </div>
            )}
          </section>
        </div>
      </div>

      {/* Local Citations & Available Reviews */}
      <section className="content-panel">
        <div className="panel-heading flex-wrap gap-2">
          <div>
            <h5>
              <MapPin size={15} className="me-1 text-primary" />
              Local citations &amp; reviews
            </h5>
            <p>
              Reviews source: {reviews.data_source || "Not connected"} · Updated:{" "}
              {formatTimestamp(reviews.last_updated)}
            </p>
          </div>
        </div>

        <div className="cat-scores-grid mb-3">
          <MetricBox
            label="Business Rating"
            value={reviews.rating != null ? `${reviews.rating} / 5` : null}
            available={reviews.available && reviews.rating != null}
            subtext={reviews.place_name || ""}
          />
          <MetricBox
            label="Review Count"
            value={reviews.review_count}
            available={reviews.available && reviews.review_count != null}
          />
          <MetricBox
            label="Organization / Local Schema"
            value={
              local.has_local_business_schema
                ? "LocalBusiness"
                : local.has_organization_schema
                ? "Organization"
                : "Not Detected"
            }
            available={true}
            subtext={local.nap?.telephone ? `Phone: ${local.nap.telephone}` : "No Schema phone"}
          />
          <MetricBox
            label="Directory Citations Found"
            value={(local.directory_citations || []).length}
            available={true}
            subtext="From crawled HTML & Schema sameAs"
          />
        </div>

        {(local.directory_citations || []).length > 0 && (
          <div className="d-flex flex-wrap gap-2">
            {local.directory_citations.map((d, idx) => (
              <a
                key={`${d.url}-${idx}`}
                href={d.url}
                target="_blank"
                rel="noopener noreferrer"
                className="badge text-bg-light border text-dark p-2 text-decoration-none"
              >
                <Star size={12} className="me-1 text-warning" />
                {d.directory} <ExternalLink size={10} className="ms-1" />
              </a>
            ))}
          </div>
        )}
      </section>

      {/* Off-Page SEO Issues with Severity Filters */}
      <section className="content-panel">
        <div className="panel-heading flex-wrap gap-2">
          <div>
            <h5>Off-Page SEO issues</h5>
            <p>
              Showing {visibleIssues.length} of {issues.length} verified Off-Page finding(s)
            </p>
          </div>
        </div>

        <div className="d-flex flex-wrap gap-2 mb-3">
          {SEVERITY_LEVELS.map((level) => (
            <button
              key={level}
              type="button"
              className={`btn btn-sm ${
                severityFilter === level ? "btn-primary" : "btn-outline-secondary"
              }`}
              onClick={() => setSeverityFilter(level)}
            >
              {level} ({counts[level] ?? 0})
            </button>
          ))}
        </div>

        <IssueTable issues={visibleIssues} />
      </section>
    </div>
  );
}
