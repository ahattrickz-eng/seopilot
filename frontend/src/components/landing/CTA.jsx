import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { useAuth } from "../../hooks/useAuth";

export default function CTA() {
  const { isAuthenticated } = useAuth();

  return (
    <section className="sp-cta-section">
      <div className="sp-container">
        <div className="sp-cta-box">
          <h2>Ready to Improve Your Website&apos;s SEO?</h2>
          <p>
            Start analyzing your website and discover opportunities to improve
            your search visibility.
          </p>
          <div className="sp-cta-actions">
            {isAuthenticated ? (
              <Link to="/dashboard" className="sp-btn sp-btn--white sp-btn--lg">
                Open Your Dashboard <ArrowRight size={17} />
              </Link>
            ) : (
              <>
                <Link to="/register" className="sp-btn sp-btn--white sp-btn--lg">
                  Get Started with SEOPilot <ArrowRight size={17} />
                </Link>
                <Link
                  to="/login"
                  className="sp-btn sp-btn--outline-light sp-btn--lg"
                >
                  Sign In
                </Link>
              </>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
