
import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import {
  Sparkles,
  WandSparkles
} from "lucide-react";

import {
  getRecommendations
} from "../services/aiService";
import { useAuth } from "../hooks/useAuth";

import RecommendationCard from "../components/RecommendationCard";
import EmptyState from "../components/EmptyState";

export default function Recommendations() {
  const { websiteId } = useParams();
  const { subscription, credits, refreshUser } = useAuth();
  const hasAiAccess = Boolean(subscription?.features?.ai_recommendations);

  const [items, setItems] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [generated, setGenerated] = useState(false);

  // Generate AI recommendations
  const generate = async () => {
    setBusy(true);
    setError("");

    try {
      const data = await getRecommendations(websiteId);

      const recommendations = Array.isArray(data)
        ? data
        : data?.recommendations;

      setItems(
        Array.isArray(recommendations)
          ? recommendations
          : []
      );

      setGenerated(true);
      await refreshUser();

    } catch (err) {
      setError(err.message);
      setItems([]);
      setGenerated(false);

    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fade-in">

      {/* Page Heading */}
      <div className="page-heading">

        <div>
          <span className="eyebrow">
            AI SEO ASSISTANT
          </span>

          <h2>AI recommendations</h2>

          <p>
            Generate actionable suggestions based on your website audit.
          </p>
        </div>

        <button
          className="btn btn-primary"
          onClick={generate}
          disabled={busy}
        >
          <WandSparkles size={17} />

          {busy
            ? "Generating..."
            : "Generate recommendations"}
        </button>

      </div>

      {/* Plan Gate & Credit Notice */}
      {!hasAiAccess ? (
        <div className="alert alert-warning d-flex justify-content-between align-items-center flex-wrap gap-2">
          <span>
            AI Recommendations are not included on the Basic (Free) plan. Upgrade to Professional (100 credits) or Business (500 credits) to unlock Gemini AI tools.
          </span>
          <Link to="/billing" className="btn btn-sm btn-primary">
            Upgrade Plan
          </Link>
        </div>
      ) : (
        <div className="fixes-notice mb-3">
          <span>
            Remaining AI Credits: <strong className="text-primary">{credits?.remaining ?? 0}</strong> · Credits are only deducted when AI succeeds.
          </span>
          <Link to="/billing" className="text-link">
            Credit History →
          </Link>
        </div>
      )}

      {/* Error Message */}
      {error && (
        <div className="alert alert-danger">
          {error}
        </div>
      )}

      {/* Recommendation Content */}
      <section className="content-panel">

        <div className="ai-banner">

          <div className="ai-banner-icon">
            <Sparkles />
          </div>

          <div>
            <strong>
              AI-powered improvement plan
            </strong>

            <p>
              Recommendations should be checked against your
              actual website content before implementation.
            </p>
          </div>

        </div>

        {/* Recommendation List */}
        {items.length > 0 ? (

          items.map((item, index) => (
            <RecommendationCard
              key={item._id || item.id || index}
              item={item}
              index={index}
            />
          ))

        ) : (

          <EmptyState
            title={
              generated
                ? "No recommendations returned"
                : "Ready to generate recommendations"
            }
            description={
              generated
                ? "The AI service returned an empty recommendation list. Check your backend logs and SEO report."
                : "Select Generate recommendations to ask the AI service for suggestions for this website."
            }
          />

        )}

      </section>

    </div>
  );
}
