
import { Sparkles, CheckCircle, Lightbulb, Code } from "lucide-react";

export default function RecommendationCard({ item, index = 0 }) {
  const priority = item.priority || "Not specified";

  const priorityClass =
    priority.toLowerCase() === "high"
      ? "danger"
      : priority.toLowerCase() === "medium"
      ? "warning"
      : priority.toLowerCase() === "low"
      ? "success"
      : "secondary";

  return (
    <article className="recommendation-card mb-3">

      {/* Header */}
      <div className="d-flex align-items-start gap-3">

        <div className="recommendation-number">
          {String(index + 1).padStart(2, "0")}
        </div>

        <div className="flex-grow-1">

          <div className="d-flex align-items-center flex-wrap gap-2 mb-2">
            <Sparkles size={17} className="text-primary" />

            <strong>
              {item.title ||
                item.issue_title ||
                item.issue ||
                item.topic ||
                "SEO improvement"}
            </strong>

            <span className={`badge text-bg-${priorityClass}`}>
              {priority}
            </span>
          </div>

          {/* Importance */}
          {item.importance && (
            <p>
              <strong>Importance:</strong> {item.importance}
            </p>
          )}

          {/* Reason */}
          {item.reason && (
            <p>
              <strong>Why this matters:</strong> {item.reason}
            </p>
          )}

          {/* Recommendation */}
          {(item.recommendation || item.suggestion || item.description) && (
            <p>
              <strong>Recommended solution:</strong>{" "}
              {item.recommendation ||
                item.suggestion ||
                item.description}
            </p>
          )}

          {/* Implementation */}
          {item.implementation && (
            <div className="mt-3">
              <h6>
                <CheckCircle size={16} className="me-2 text-success" />
                Implementation steps
              </h6>

              <p>{item.implementation}</p>
            </div>
          )}

          {/* Example */}
          {item.example && (
            <div className="mt-3">
              <h6>
                <Code size={16} className="me-2 text-primary" />
                Example
              </h6>

              <pre className="bg-light p-3 rounded">
                <code>{item.example}</code>
              </pre>
            </div>
          )}

          {/* Expected Impact */}
          {item.expected_impact && (
            <div className="mt-2">
              <Lightbulb size={16} className="me-2 text-warning" />
              <strong>Expected impact:</strong>{" "}
              {item.expected_impact}
            </div>
          )}

        </div>
      </div>

    </article>
  );
}
