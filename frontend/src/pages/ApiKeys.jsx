import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Check,
  Copy,
  Globe,
  KeyRound,
  Plus,
  RefreshCw,
  RotateCw,
  ShieldAlert,
  Trash2,
} from "lucide-react";

import { useAuth } from "../hooks/useAuth";
import {
  generateApiKey,
  listApiKeys,
  revokeApiKey,
  rotateApiKey,
} from "../services/apiKeyService";
import Loading from "../components/Loading";

export default function ApiKeys() {
  const { user } = useAuth();
  const [keys, setKeys] = useState([]);
  const [connections, setConnections] = useState([]);
  const [name, setName] = useState("WordPress Production Site");
  const [allowedDomain, setAllowedDomain] = useState("");
  const [expiresInDays, setExpiresInDays] = useState(365);

  const [newPlaintextKey, setNewPlaintextKey] = useState("");
  const [copied, setCopied] = useState(false);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const effectivePlan = user?.subscription?.effective_plan || "basic";
  const hasPremiumWp = effectivePlan === "professional" || effectivePlan === "business";

  const load = useCallback(async () => {
    setError("");
    try {
      const data = await listApiKeys();
      setKeys(data.api_keys || []);
      setConnections(data.wordpress_connections || []);
    } catch (err) {
      setError(err.message || "Unable to load API keys.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleGenerate = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    setMessage("");
    setNewPlaintextKey("");
    try {
      const res = await generateApiKey({
        name: name.trim(),
        allowed_domain: allowedDomain.trim(),
        expires_in_days: Number(expiresInDays) || 365,
      });
      setNewPlaintextKey(res.api_key);
      setMessage(res.message);
      setAllowedDomain("");
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleRotate = async (keyId) => {
    if (!window.confirm("Rotate this API key? The old key will be revoked immediately.")) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const res = await rotateApiKey(keyId);
      setNewPlaintextKey(res.api_key);
      setMessage(res.message);
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleRevoke = async (keyId) => {
    if (!window.confirm("Revoke this API key immediately? Connected WordPress sites using it will lose premium access.")) {
      return;
    }
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const res = await revokeApiKey(keyId);
      setMessage(res.message);
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleCopy = async () => {
    if (!newPlaintextKey) return;
    try {
      await navigator.clipboard.writeText(newPlaintextKey);
      setCopied(true);
      setTimeout(() => setCopied(false), 2500);
    } catch {
      setError("Could not copy automatically. Please copy the key manually.");
    }
  };

  if (loading) {
    return <Loading label="Loading API keys & WordPress connections..." />;
  }

  return (
    <div className="fade-in">
      <div className="page-heading">
        <div>
          <span className="eyebrow">WORDPRESS PREMIUM INTEGRATION</span>
          <h2>API Keys &amp; WordPress Plugin</h2>
          <p>
            Generate hashed API keys to connect your SEOPilot Professional or Business account to the WordPress plugin.
          </p>
        </div>
        <button type="button" className="btn btn-sm btn-outline-secondary" onClick={load}>
          <RefreshCw size={14} /> Refresh
        </button>
      </div>

      {error && <div className="alert alert-danger">{error}</div>}
      {message && <div className="alert alert-success">{message}</div>}

      {/* One-time plaintext secret banner */}
      {newPlaintextKey && (
        <div className="alert alert-primary border-primary mb-4">
          <div className="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-2">
            <strong>Copy your new API key now (shown only once):</strong>
            <button type="button" className="btn btn-sm btn-primary" onClick={handleCopy}>
              {copied ? <Check size={14} /> : <Copy size={14} />}
              {copied ? "Copied!" : "Copy API Key"}
            </button>
          </div>
          <code className="d-block p-2 bg-dark text-light rounded user-select-all">
            {newPlaintextKey}
          </code>
          <small className="d-block mt-2">
            Paste this key in WordPress Admin → <strong>SEOPilot → Account Connection</strong>.
          </small>
        </div>
      )}

      {/* Plan gate notice for Basic users */}
      {!hasPremiumWp ? (
        <section className="content-panel mb-4 border-primary">
          <div className="d-flex align-items-start gap-3">
            <ShieldAlert size={28} className="text-primary flex-shrink-0 mt-1" />
            <div>
              <h5>WordPress Premium API Keys Require a Paid Plan</h5>
              <p className="text-muted mb-3">
                Anyone can use the <strong>SEOPILOT – AI SEO ANALYZER</strong> WordPress plugin for free standard SEO analysis and downloadable reports without an API key.
                To unlock AI Recommendations, AI SEO Optimization, and AI Content Suggestions inside WordPress, upgrade to a Professional (100 credits) or Business (500 credits) plan.
              </p>
              <Link to="/billing" className="btn btn-primary btn-sm">
                Upgrade Plan to Generate API Keys
              </Link>
            </div>
          </div>
        </section>
      ) : (
        <section className="content-panel mb-4">
          <h5 className="mb-1">Generate New WordPress API Key</h5>
          <p className="muted mb-3">
            Keys are stored as SHA-256 hashes in MySQL. Optional domain restriction locks the key to a single WordPress domain.
          </p>
          <form className="row g-3 align-items-end" onSubmit={handleGenerate}>
            <div className="col-md-4">
              <label>Key Name</label>
              <input
                className="form-control"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Main WordPress Blog"
              />
            </div>
            <div className="col-md-4">
              <label>
                Allowed Domain <span className="muted">(optional)</span>
              </label>
              <input
                className="form-control"
                value={allowedDomain}
                onChange={(e) => setAllowedDomain(e.target.value)}
                placeholder="example.com"
              />
            </div>
            <div className="col-md-2">
              <label>Expiry (Days)</label>
              <input
                type="number"
                className="form-control"
                min={1}
                max={730}
                value={expiresInDays}
                onChange={(e) => setExpiresInDays(e.target.value)}
              />
            </div>
            <div className="col-md-2">
              <button type="submit" className="btn btn-primary w-100" disabled={busy}>
                <Plus size={16} /> Generate
              </button>
            </div>
          </form>
        </section>
      )}

      {/* Existing API Keys Table */}
      <section className="content-panel mb-4">
        <div className="panel-heading">
          <div>
            <h5>
              <KeyRound size={16} className="me-1 text-primary" />
              Your API Keys
            </h5>
            <p>Revoke or rotate keys anytime without affecting your account password.</p>
          </div>
        </div>

        {keys.length > 0 ? (
          <div className="table-responsive">
            <table className="table align-middle issue-table mb-0">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Key Prefix</th>
                  <th>Domain Restriction</th>
                  <th>Status</th>
                  <th>Requests</th>
                  <th>Expires</th>
                  <th className="text-end">Actions</th>
                </tr>
              </thead>
              <tbody>
                {keys.map((k) => (
                  <tr key={k.id}>
                    <td className="fw-semibold text-dark">{k.name}</td>
                    <td>
                      <code>{k.key_prefix}</code>
                    </td>
                    <td>{k.allowed_domain || "Any domain"}</td>
                    <td>
                      <span
                        className={`badge rounded-pill ${
                          k.status === "active"
                            ? "text-bg-success"
                            : k.status === "expired"
                            ? "text-bg-warning"
                            : "text-bg-danger"
                        }`}
                      >
                        {k.status}
                      </span>
                    </td>
                    <td>{k.usage_count}</td>
                    <td>
                      {k.expires_at ? new Date(k.expires_at).toLocaleDateString() : "—"}
                    </td>
                    <td className="text-end" style={{ whiteSpace: "nowrap" }}>
                      {k.status === "active" && (
                        <div className="d-inline-flex gap-1">
                          <button
                            type="button"
                            className="btn btn-sm btn-outline-primary"
                            disabled={busy}
                            onClick={() => handleRotate(k.id)}
                            title="Rotate key"
                          >
                            <RotateCw size={13} /> Rotate
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm btn-outline-danger"
                            disabled={busy}
                            onClick={() => handleRevoke(k.id)}
                            title="Revoke key"
                          >
                            <Trash2 size={13} /> Revoke
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty-state py-3">No API keys generated yet.</div>
        )}
      </section>

      {/* Connected WordPress Sites */}
      <section className="content-panel">
        <div className="panel-heading">
          <div>
            <h5>
              <Globe size={16} className="me-1 text-primary" />
              Connected WordPress Websites
            </h5>
            <p>WordPress installations authenticated with your SEOPilot API keys.</p>
          </div>
        </div>

        {connections.length > 0 ? (
          <div className="table-responsive">
            <table className="table align-middle issue-table mb-0">
              <thead>
                <tr>
                  <th>Site URL</th>
                  <th>Plan</th>
                  <th>Status</th>
                  <th>Plugin / WP</th>
                  <th>API / AI Calls</th>
                  <th>Last Seen</th>
                </tr>
              </thead>
              <tbody>
                {connections.map((c) => (
                  <tr key={c.id}>
                    <td className="fw-semibold text-dark">{c.site_url}</td>
                    <td className="text-capitalize">{c.plan}</td>
                    <td>
                      <span
                        className={`badge rounded-pill ${
                          c.status === "connected" ? "text-bg-success" : "text-bg-secondary"
                        }`}
                      >
                        {c.status}
                      </span>
                    </td>
                    <td>
                      v{c.plugin_version || "1.0.0"} / WP {c.wp_version || "—"}
                    </td>
                    <td>
                      {c.api_requests} API · {c.ai_requests} AI
                    </td>
                    <td>
                      {c.last_seen_at ? new Date(c.last_seen_at).toLocaleString() : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty-state py-3">
            No WordPress websites connected yet. Install <code>seopilot-ai-seo-analyzer</code> in WordPress and paste your API key under Account Connection.
          </div>
        )}
      </section>
    </div>
  );
}
