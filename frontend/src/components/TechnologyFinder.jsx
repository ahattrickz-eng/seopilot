import { useEffect, useState } from "react";
import { CheckCircle2, RefreshCw, Search, XCircle } from "lucide-react";

import { getTechnologies, scanTechnologies } from "../services/seoService";
import TechStackCard from "./TechStackCard";

const has = (text, q) => String(text || "").toLowerCase().includes(q);

/** Which technology a website uses, with a search and a free live check. */
export default function TechnologyFinder({ websiteId }) {
  const [data, setData] = useState(null); // { technologies, known, checked_at }
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [scanning, setScanning] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    getTechnologies(websiteId)
      .then((d) => active && setData(d))
      .catch((e) => active && setError(e.message || "Unable to load the technology list."))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [websiteId]);

  const scan = async () => {
    setScanning(true);
    setError("");
    try {
      setData(await scanTechnologies(websiteId));
    } catch (e) {
      setError(e.message || "Unable to check the website now.");
    } finally {
      setScanning(false);
    }
  };

  const stack = data?.technologies;
  const found = stack?.technologies || [];
  const q = query.trim().toLowerCase();
  const matches = q ? found.filter((t) => has(t.name, q) || t.categories.some((c) => has(c, q))) : [];
  const foundNames = new Set(found.map((t) => t.name));
  const missing = q ? (data?.known || []).filter((k) => !foundNames.has(k.name) && (has(k.name, q) || has(k.category, q))) : [];

  return (
    <div className="fixes-stack">
      <section className="content-panel">
        <div className="panel-heading flex-wrap gap-2">
          <div>
            <h5 className="mb-1">Which technology does this website use?</h5>
            <p>
              Found by fixed rules from your pages, not by AI. It is free and uses no credits.
              {data?.checked_at && ` Last checked ${new Date(data.checked_at).toLocaleString()}.`}
            </p>
          </div>
          <button type="button" className="btn btn-sm btn-primary px-3 py-2" disabled={scanning || loading} onClick={scan}>
            <RefreshCw size={14} /> {scanning ? "Checking your website..." : "Check again"}
          </button>
        </div>

        {error && (
          <div className="alert alert-warning py-2" role="alert">
            {error}
          </div>
        )}

        <div className="input-group" style={{ maxWidth: 480 }}>
          <span className="input-group-text bg-white">
            <Search size={15} aria-hidden="true" />
          </span>
          <input
            type="search"
            className="form-control"
            placeholder="Search: WordPress, Shopify, analytics..."
            aria-label="Search technology"
            value={query}
            disabled={!data}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>

        {q && (
          <div className="mt-3" aria-live="polite">
            {matches.map((t) => (
              <div key={t.name} className="d-flex align-items-start gap-2 py-2 border-bottom">
                <CheckCircle2 size={17} color="#16a34a" className="flex-shrink-0 mt-1" aria-hidden="true" />
                <div>
                  <strong>
                    {t.name} {t.version}
                  </strong>{" "}
                  <span className="text-muted small">
                    · {t.categories.join(", ")} · {t.confidence < 100 ? "Likely used" : "Used on your site"}
                  </span>
                  <div className="small text-muted text-break">
                    Why: {t.evidence}
                    {t.found_on && ` (seen on ${t.found_on})`}
                  </div>
                </div>
              </div>
            ))}
            {missing.length > 0 && (
              <div className="d-flex align-items-start gap-2 py-2">
                <XCircle size={17} color="#64748b" className="flex-shrink-0 mt-1" aria-hidden="true" />
                <span className="small">
                  <strong>Not found on your site:</strong> {missing.map((k) => k.name).join(", ")}
                </span>
              </div>
            )}
            {!matches.length && !missing.length && (
              <p className="small text-muted mb-0">We do not check for “{query.trim()}” yet, so we cannot say if it is used.</p>
            )}
          </div>
        )}
      </section>

      {loading && <p className="text-muted">Loading...</p>}
      {!loading && stack && <TechStackCard data={stack} />}
    </div>
  );
}
