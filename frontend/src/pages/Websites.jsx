import { useEffect, useState } from "react";
import { BarChart3, Clock3, Globe, Layers, Plus, Search, Trash2 } from "lucide-react";
import { Link, useLocation } from "react-router-dom";

import { addWebsite, deleteWebsite, getWebsites } from "../services/websiteService";
import { useAuth } from "../hooks/useAuth";
import { scoreTone } from "../utils/optimizationModules";

import Loading from "../components/Loading";
import EmptyState from "../components/EmptyState";

export default function Websites() {
  const { subscription } = useAuth();
  const location = useLocation();
  const [items, setItems] = useState([]);
  const [url, setUrl] = useState(location.state?.prefillUrl || "");
  const [name, setName] = useState("");

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [confirmId, setConfirmId] = useState("");
  const [deletingId, setDeletingId] = useState("");

  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [addedId, setAddedId] = useState("");

  const refresh = async () => {
    const data = await getWebsites();
    setItems(data.websites || []);
  };

  useEffect(() => {
    refresh()
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, []);

  const clearMessages = () => {
    setError("");
    setSuccess("");
    setAddedId("");
  };

  const submit = async (e) => {
    e.preventDefault();
    clearMessages();
    setBusy(true);

    const typed = url.trim();
    const fullUrl = /^https?:\/\//i.test(typed) ? typed : `https://${typed}`;

    try {
      const data = await addWebsite({ url: fullUrl, name: name.trim() || typed });
      setUrl("");
      setName("");
      setAddedId(data.website?.id || "");
      setSuccess("Website added.");
      await refresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const remove = async (site) => {
    clearMessages();
    setDeletingId(site.id);
    try {
      await deleteWebsite(site.id);
      setConfirmId("");
      setSuccess(`${site.name || site.url} was removed.`);
      await refresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setDeletingId("");
    }
  };

  if (loading) {
    return <Loading label="Loading websites..." />;
  }

  const maxSites = subscription?.limits?.max_websites || 0;
  const atLimit = maxSites > 0 && items.length >= maxSites;

  return (
    <div className="fade-in">
      <div className="page-heading">
        <div>
          <span className="eyebrow">WEBSITE MANAGEMENT</span>
          <h2>My websites</h2>
          <p>
            Add a website, run an audit and follow its scores.{" "}
            <span className="badge text-bg-light border text-dark ms-1">
              {items.length} / {maxSites > 0 ? maxSites : "∞"} on {subscription?.plan_name || "Basic"} plan
            </span>
          </p>
        </div>
        <Link to="/history" className="btn btn-sm btn-outline-primary">
          <Clock3 size={15} /> Analysis history
        </Link>
      </div>

      <section className="content-panel">
        <h5 className="mb-1">Add a new website</h5>
        <p className="muted">Enter the website address, for example www.yoursite.com</p>

        {atLimit ? (
          <div className="alert alert-warning mb-0">
            Your plan allows {maxSites} website(s). <Link to="/billing">Upgrade your plan</Link> to add more.
          </div>
        ) : (
          <form className="add-site-form" onSubmit={submit}>
            <div className="flex-grow-1">
              <label htmlFor="site-url">Website URL</label>
              <input
                id="site-url"
                className="form-control"
                type="text"
                inputMode="url"
                autoCapitalize="none"
                required
                placeholder="www.yoursite.com"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
              />
            </div>
            <div className="flex-grow-1">
              <label htmlFor="site-name">
                Display name <span className="muted">(optional)</span>
              </label>
              <input
                id="site-name"
                className="form-control"
                placeholder="My website"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </div>
            <button type="submit" className="btn btn-primary align-self-end" disabled={busy || !url.trim()}>
              <Plus size={17} /> {busy ? "Adding..." : "Add website"}
            </button>
          </form>
        )}

        {error && <div className="alert alert-danger mt-3 mb-0" role="alert">{error}</div>}
        {success && (
          <div className="alert alert-success mt-3 mb-0" role="status">
            {success} {addedId && <Link to={`/analysis/${addedId}`}>Run its first audit</Link>}
          </div>
        )}
      </section>

      <section className="content-panel mt-4">
        <div className="panel-heading">
          <div>
            <h5>Connected websites</h5>
            <p>{items.length} website(s), with the result of the latest audit</p>
          </div>
        </div>

        {items.length === 0 ? (
          <EmptyState title="No websites yet" description="Use the form above to add your first website." />
        ) : (
          <div className="table-responsive">
            <table className="table align-middle issue-table mb-0">
              <thead>
                <tr>
                  <th>Website</th>
                  <th>SEO score</th>
                  <th>Module score</th>
                  <th>Issues</th>
                  <th>Last audit</th>
                  <th>Audits</th>
                  <th className="text-end">Actions</th>
                </tr>
              </thead>
              <tbody>
                {items.map((site) => (
                  <tr key={site.id}>
                    <td style={{ minWidth: 190 }}>
                      <div className="d-flex align-items-center gap-2">
                        <Globe size={18} className="flex-shrink-0" style={{ color: "#5856e8" }} />
                        <div>
                          <strong className="text-break">{site.name || site.url}</strong>
                          {site.name !== site.url && <small className="text-muted text-break d-block">{site.url}</small>}
                        </div>
                      </div>
                    </td>
                    <td className="fw-bold" style={{ color: scoreTone(site.latest_score) }}>{site.latest_score ?? "—"}</td>
                    <td className="fw-bold" style={{ color: scoreTone(site.module_score) }}>{site.module_score ?? "—"}</td>
                    <td>{site.latest_issues ?? "—"}</td>
                    <td>{site.last_audit_at ? new Date(site.last_audit_at).toLocaleString() : "Not audited yet"}</td>
                    <td>
                      {site.audit_count > 0 ? <Link to={`/history?website=${site.id}`}>{site.audit_count}</Link> : 0}
                    </td>
                    <td className="text-end">
                      {confirmId === site.id ? (
                        <div className="d-flex flex-wrap justify-content-end align-items-center gap-2">
                          <small className="text-danger text-start" style={{ maxWidth: 230 }}>
                            This also deletes its {site.audit_count} audit report(s) from your account. You can&apos;t undo it.
                          </small>
                          <button type="button" className="btn btn-sm btn-danger" disabled={deletingId === site.id} onClick={() => remove(site)}>
                            {deletingId === site.id ? "Deleting..." : "Delete"}
                          </button>
                          <button type="button" className="btn btn-sm btn-outline-secondary" disabled={deletingId === site.id} onClick={() => setConfirmId("")}>
                            Cancel
                          </button>
                        </div>
                      ) : (
                        <div className="d-flex flex-wrap justify-content-end gap-1">
                          <Link className="btn btn-sm btn-primary" to={`/analysis/${site.id}`}>
                            <Search size={14} /> Audit
                          </Link>
                          {site.audit_count > 0 && (
                            <>
                              <Link className="btn btn-sm btn-outline-secondary" to={`/report/${site.id}`}>
                                <BarChart3 size={14} /> Report
                              </Link>
                              <Link className="btn btn-sm btn-outline-secondary" to={`/history?website=${site.id}`}>
                                <Clock3 size={14} /> History
                              </Link>
                            </>
                          )}
                          <Link className="btn btn-sm btn-outline-secondary" to={`/modules/${site.id}`}>
                            <Layers size={14} /> Modules
                          </Link>
                          <button
                            type="button"
                            className="btn btn-sm btn-outline-danger"
                            aria-label={`Remove ${site.name || site.url}`}
                            title="Remove website"
                            onClick={() => setConfirmId(site.id)}
                          >
                            <Trash2 size={14} />
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
