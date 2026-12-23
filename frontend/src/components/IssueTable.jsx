import { useState } from "react";
import {
  AlertCircle,
  AlertOctagon,
  AlertTriangle,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Info,
  ShieldCheck,
} from "lucide-react";

function normalizeReadableSeverity(severity) {
  const val = String(severity || "Low").trim().toLowerCase();
  if (val === "critical") return "Critical";
  if (val === "high") return "High";
  if (val === "medium" || val === "warning") return "Medium";
  if (val === "info") return "Info";
  return "Low";
}

function getIssueGroupMeta(item, severity) {
  const grp =
    item.issue_group ||
    (severity === "Critical" || severity === "High"
      ? "critical_error"
      : severity === "Medium"
      ? "warning"
      : "recommendation");

  if (grp === "critical_error") {
    return { label: "Critical Error", cls: "bg-danger-subtle text-danger border-danger-subtle" };
  }
  if (grp === "warning") {
    return { label: "Warning", cls: "bg-warning-subtle text-warning-emphasis border-warning-subtle" };
  }
  return { label: "Recommendation", cls: "bg-info-subtle text-info-emphasis border-info-subtle" };
}

function getConfidenceBadge(confidence) {
  const c = String(confidence || "Medium").trim();
  const low = c.toLowerCase();
  if (low === "high") {
    return { label: "High", style: { background: "#dcfce7", color: "#15803d" } };
  }
  if (low === "low") {
    return { label: "Low", style: { background: "#f1f5f9", color: "#475569" } };
  }
  return { label: "Medium", style: { background: "#fef3c7", color: "#b45309" } };
}

function SeverityBadge({ severity }) {
  const label = normalizeReadableSeverity(severity);

  if (label === "Critical") {
    return (
      <span className="badge rounded-pill text-bg-danger d-inline-flex align-items-center gap-1">
        <AlertOctagon size={13} />
        <span>Critical</span>
      </span>
    );
  }
  if (label === "High") {
    return (
      <span
        className="badge rounded-pill d-inline-flex align-items-center gap-1"
        style={{ background: "#fee2e2", color: "#b91c1c" }}
      >
        <AlertCircle size={13} />
        <span>High</span>
      </span>
    );
  }
  if (label === "Medium") {
    return (
      <span className="badge rounded-pill text-bg-warning d-inline-flex align-items-center gap-1">
        <AlertTriangle size={13} />
        <span>Medium</span>
      </span>
    );
  }
  if (label === "Info") {
    return (
      <span className="badge rounded-pill text-bg-secondary d-inline-flex align-items-center gap-1">
        <Info size={13} />
        <span>Info</span>
      </span>
    );
  }
  return (
    <span className="badge rounded-pill text-bg-light border text-primary d-inline-flex align-items-center gap-1">
      <Info size={13} />
      <span>Low</span>
    </span>
  );
}

function IssueRow({ item }) {
  const [expanded, setExpanded] = useState(false);

  const title = String(item.title || item.issue || item.name || "SEO issue");
  const category = item.category ? String(item.category) : "Technical SEO";
  const severity = normalizeReadableSeverity(item.severity || item.priority);
  const groupMeta = getIssueGroupMeta(item, severity);
  const confMeta = getConfidenceBadge(item.confidence);
  const explanation = String(item.explanation || item.description || "");
  const currentValue = item.current_value ? String(item.current_value) : "";
  const problematicHtml = item.problematic_html ? String(item.problematic_html) : "";
  const expectedValue = item.expected_value ? String(item.expected_value) : "";
  const recommendation = String(
    item.suggested_fix ||
      item.recommendation ||
      item.suggestion ||
      "No recommendation available."
  );

  const affectedPages = Array.isArray(item.affected_pages)
    ? item.affected_pages.filter((p) => typeof p === "string" && p)
    : item.page_url
    ? [String(item.page_url)]
    : [];

  const affectedPagesCount =
    item.affected_pages_count || affectedPages.length || item.affected_count || 1;
  const totalOccurrences =
    item.total_occurrences || affectedPagesCount;

  const pageDetails = Array.isArray(item.affected_page_details)
    ? item.affected_page_details
    : [];

  const affectedLinks = Array.isArray(item.affected_links)
    ? item.affected_links
    : [];

  return (
    <>
      <tr
        onClick={() => setExpanded((v) => !v)}
        style={{ cursor: "pointer" }}
      >
        <td>
          <div className="fw-semibold text-dark">{title}</div>
          <div className="d-flex align-items-center flex-wrap gap-1 mt-1">
            <span className="small text-muted">{category}</span>
            <span className={`badge border ${groupMeta.cls}`} style={{ fontSize: 10 }}>
              {groupMeta.label}
            </span>
            <span className="badge bg-light text-secondary border" style={{ fontSize: 10 }}>
              {item.scope === "website" ? "Website-level" : "Page-level"}
            </span>
          </div>
        </td>

        <td>
          <div className="d-flex flex-column align-items-start gap-1">
            <SeverityBadge severity={severity} />
            <span
              className="badge rounded-pill d-inline-flex align-items-center gap-1"
              style={{ ...confMeta.style, fontSize: 10 }}
              title="Detection confidence level"
            >
              <ShieldCheck size={10} />
              {confMeta.label} confidence
            </span>
          </div>
        </td>

        <td>
          <div className="d-flex flex-column align-items-start gap-1">
            <span className="badge bg-secondary-subtle text-secondary-emphasis">
              {affectedPagesCount} {affectedPagesCount === 1 ? "page" : "pages"}
            </span>
            <small className="text-muted" style={{ fontSize: 10.5 }}>
              {totalOccurrences} {totalOccurrences === 1 ? "occurrence" : "occurrences"}
            </small>
          </div>
        </td>

        <td>
          <div>{recommendation}</div>
          {currentValue && (
            <small className="text-muted d-block mt-1">
              Detected: {currentValue.slice(0, 110)}
              {currentValue.length > 110 ? "..." : ""}
            </small>
          )}
        </td>

        <td className="text-end">
          <button
            type="button"
            className="btn btn-sm btn-link text-decoration-none p-1"
            aria-expanded={expanded}
            onClick={(e) => {
              e.stopPropagation();
              setExpanded((v) => !v);
            }}
          >
            {expanded ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
          </button>
        </td>
      </tr>

      {expanded && (
        <tr className="issue-detail-row">
          <td colSpan={5} style={{ background: "#f8faff", padding: "16px 20px" }}>
            <div className="d-grid gap-3">
              {explanation && (
                <div>
                  <strong className="small d-block text-uppercase text-muted mb-1">
                    Explanation
                  </strong>
                  <p className="mb-0 small text-dark">{explanation}</p>
                </div>
              )}

              <div className="row g-3">
                {currentValue && (
                  <div className="col-md-6">
                    <strong className="small d-block text-uppercase text-muted mb-1">
                      Detected Value
                    </strong>
                    <code className="d-block p-2 rounded bg-white border small text-break text-dark">
                      {currentValue}
                    </code>
                  </div>
                )}

                {expectedValue && (
                  <div className="col-md-6">
                    <strong className="small d-block text-uppercase text-muted mb-1">
                      Expected Value
                    </strong>
                    <code
                      className="d-block p-2 rounded border small text-break"
                      style={{ background: "#f3fcf7", borderColor: "#c3e6cb", color: "#15803d" }}
                    >
                      {expectedValue}
                    </code>
                  </div>
                )}
              </div>

              {problematicHtml && (
                <div>
                  <strong className="small d-block text-uppercase text-muted mb-1">
                    Problematic HTML
                  </strong>
                  <pre
                    className="mb-0 p-2 rounded border small"
                    style={{
                      background: "#fff9f8",
                      borderColor: "#f8d7da",
                      color: "#991b1b",
                      whiteSpace: "pre-wrap",
                      wordBreak: "break-word",
                    }}
                  >
                    {problematicHtml}
                  </pre>
                </div>
              )}

              <div>
                <strong className="small d-block text-uppercase text-muted mb-1">
                  Recommended Fix
                </strong>
                <p className="mb-0 small text-success fw-semibold">
                  {recommendation}
                </p>
              </div>

              {affectedPages.length > 0 && (
                <div>
                  <strong className="small d-block text-uppercase text-muted mb-1">
                    Exact Affected Page URLs ({affectedPagesCount} unique{" "}
                    {affectedPagesCount === 1 ? "page" : "pages"} · {totalOccurrences} total{" "}
                    {totalOccurrences === 1 ? "occurrence" : "occurrences"})
                  </strong>
                  <ul className="mb-0 ps-3" style={{ maxHeight: 200, overflowY: "auto" }}>
                    {pageDetails.length > 0
                      ? pageDetails.map((pd, idx) => (
                          <li key={`${pd.url}-${idx}`} className="small mb-1">
                            <a
                              href={pd.url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="fw-semibold text-break"
                            >
                              {pd.url}
                              <ExternalLink size={11} className="ms-1" />
                            </a>
                            {pd.occurrences > 1 && (
                              <span className="badge text-bg-light border ms-2">
                                {pd.occurrences}x
                              </span>
                            )}
                            {pd.detected_value && (
                              <span className="text-muted ms-2">
                                — {pd.detected_value.slice(0, 90)}
                              </span>
                            )}
                          </li>
                        ))
                      : affectedPages.map((page, idx) => (
                          <li key={`${page}-${idx}`} className="small mb-1">
                            <a
                              href={page}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="text-break"
                            >
                              {page}
                              <ExternalLink size={11} className="ms-1" />
                            </a>
                          </li>
                        ))}
                  </ul>
                </div>
              )}

              {affectedLinks.length > 0 && (
                <div>
                  <strong className="small d-block text-uppercase text-muted mb-1">
                    Affected Links / Assets ({affectedLinks.length})
                  </strong>
                  <ul className="mb-0 ps-3">
                    {affectedLinks.map((link, idx) => {
                      const linkUrl =
                        typeof link === "string" ? link : link?.url;
                      if (!linkUrl) return null;
                      return (
                        <li key={`${linkUrl}-${idx}`} className="small mb-1">
                          <a
                            href={linkUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="text-break"
                          >
                            {linkUrl}
                            <ExternalLink size={11} className="ms-1" />
                          </a>
                          {typeof link === "object" && link.type && (
                            <span className="text-muted ms-1">
                              ({link.type})
                            </span>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                </div>
              )}
            </div>
          </td>
        </tr>
      )}
    </>
  );
}

export default function IssueTable({ issues = [] }) {
  if (!issues.length) {
    return (
      <div className="empty-state">
        No SEO issues match the current filters.
      </div>
    );
  }

  return (
    <div className="table-responsive">
      <table className="table align-middle issue-table mb-0">
        <thead>
          <tr>
            <th>Issue, Category &amp; Group</th>
            <th>Severity &amp; Confidence</th>
            <th>Pages &amp; Occurrences</th>
            <th>Recommended Fix</th>
            <th className="text-end">Details</th>
          </tr>
        </thead>
        <tbody>
          {issues.map((item, idx) => (
            <IssueRow
              key={item._id || item.id || `${item.title}-${idx}`}
              item={item}
            />
          ))}
        </tbody>
      </table>
    </div>
  );
}
