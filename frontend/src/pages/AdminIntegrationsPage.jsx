import { useCallback, useEffect, useState } from "react";
import {
  fetchAdminIntegrations,
  rollbackAdminIntegrationKey,
  testAdminIntegrationConnection,
  validateAndUpdateIntegrationKey,
} from "../api/adminApi";

function formatTimestamp(iso) {
  if (!iso) return "Never";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleString();
}

function statusBadgeLabel(status) {
  switch (status) {
    case "valid":
      return "Valid";
    case "invalid":
      return "Invalid Key";
    case "quota_exhausted":
      return "Quota Exhausted";
    case "rate_limited":
      return "Rate Limited";
    case "timeout":
      return "Timeout";
    case "provider_outage":
      return "Provider Outage";
    case "unconfigured":
      return "Unconfigured";
    default:
      return "Untested";
  }
}

export default function AdminIntegrationsPage() {
  const [integrations, setIntegrations] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [draftKeys, setDraftKeys] = useState({});
  const [showKey, setShowKey] = useState({});
  const [busyProvider, setBusyProvider] = useState("");

  const loadIntegrations = useCallback(async (signal) => {
    setLoading(true);
    setError("");
    try {
      const res = await fetchAdminIntegrations({ signal });
      if (!signal?.aborted) {
        setIntegrations(res.integrations || []);
      }
    } catch (err) {
      if (err?.name !== "AbortError" && !signal?.aborted) {
        setError(err?.message || "Unable to load API integrations.");
      }
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    loadIntegrations(controller.signal);
    return () => controller.abort();
  }, [loadIntegrations]);

  function replaceProviderInList(updated) {
    setIntegrations((prev) =>
      prev.map((item) => (item.provider === updated.provider ? updated : item))
    );
  }

  async function handleValidateAndUpdate(e, provider) {
    e.preventDefault();
    const candidate = (draftKeys[provider] || "").trim();
    if (!candidate) {
      setError("Please enter a replacement API key before validating.");
      return;
    }
    setBusyProvider(provider);
    setError("");
    setNotice("");
    try {
      const res = await validateAndUpdateIntegrationKey(provider, candidate);
      if (res.integration) {
        replaceProviderInList(res.integration);
      }
      // Clear temporary key input immediately after activation
      setDraftKeys((prev) => ({ ...prev, [provider]: "" }));
      setShowKey((prev) => ({ ...prev, [provider]: false }));
      setNotice(
        `${res.integration?.label || provider} API key validated, encrypted, and activated without restart.`
      );
    } catch (err) {
      setError(err?.message || "Validation failed. Existing credential was preserved.");
    } finally {
      setBusyProvider("");
    }
  }

  async function handleTestConnection(provider) {
    setBusyProvider(provider);
    setError("");
    setNotice("");
    try {
      const res = await testAdminIntegrationConnection(provider);
      const test = res.test || {};
      if (test.valid) {
        setNotice(test.message || "Connection test succeeded.");
      } else {
        setError(test.message || "Connection test failed.");
      }
      await loadIntegrations();
    } catch (err) {
      setError(err?.message || "Unable to test integration connection.");
    } finally {
      setBusyProvider("");
    }
  }

  async function handleRollback(provider) {
    setBusyProvider(provider);
    setError("");
    setNotice("");
    try {
      const res = await rollbackAdminIntegrationKey(provider);
      if (res.integration) {
        replaceProviderInList(res.integration);
      }
      setNotice(`${res.integration?.label || provider} rolled back to previous credential.`);
    } catch (err) {
      setError(err?.message || "Unable to roll back credential.");
    } finally {
      setBusyProvider("");
    }
  }

  return (
    <div className="stack-lg">
      <div className="page-header">
        <div>
          <h1>API &amp; Integrations</h1>
          <p className="muted">
            Validate and replace external API keys at runtime. Keys are encrypted with AES-256-GCM in MongoDB Atlas and take effect immediately without restarting the backend.
          </p>
        </div>
        <button
          type="button"
          className="button button-secondary"
          disabled={loading || Boolean(busyProvider)}
          onClick={() => loadIntegrations()}
        >
          Refresh Status
        </button>
      </div>

      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}
      {notice && (
        <div className="alert alert-success" role="status">
          <strong>{notice}</strong>
        </div>
      )}

      {loading && integrations.length === 0 ? (
        <div className="card">
          <p className="muted">Loading integration configurations...</p>
        </div>
      ) : (
        <div className="admin-integrations-grid">
          {integrations.map((item) => {
            const isBusy = busyProvider === item.provider;
            const draft = draftKeys[item.provider] || "";
            const isShown = Boolean(showKey[item.provider]);
            return (
              <section key={item.provider} className="card stack" data-testid={`integration-card-${item.provider}`}>
                <div className="section-header">
                  <div>
                    <h2 style={{ margin: 0, fontSize: "1.15rem" }}>{item.label}</h2>
                    <p className="muted" style={{ margin: "0.2rem 0 0", fontSize: "0.84rem" }}>
                      {item.description}
                    </p>
                  </div>
                  <span className={`badge ${item.validation_status === "valid" ? "cm-badge-valid" : ""}`}>
                    {statusBadgeLabel(item.validation_status)}
                  </span>
                </div>

                <div className="cm-integration-meta">
                  <div>
                    <span className="muted">Configured</span>
                    <strong>{item.configured ? "Yes" : "No"}</strong>
                  </div>
                  <div>
                    <span className="muted">Source</span>
                    <strong>
                      {item.source === "database_override"
                        ? "Encrypted DB Override"
                        : item.source === "environment"
                          ? "Environment Default"
                          : "Unconfigured"}
                    </strong>
                  </div>
                  <div>
                    <span className="muted">Active Key</span>
                    <code>{item.masked_key || "None"}</code>
                  </div>
                  <div>
                    <span className="muted">Version</span>
                    <strong>{item.credential_version > 0 ? `v${item.credential_version}` : "Env"}</strong>
                  </div>
                  <div>
                    <span className="muted">Last Validated</span>
                    <strong>{formatTimestamp(item.last_validated_at)}</strong>
                  </div>
                  <div>
                    <span className="muted">Last Updated</span>
                    <strong>{formatTimestamp(item.last_updated_at)}</strong>
                  </div>
                </div>

                {item.last_error && (
                  <div className="alert alert-error" style={{ fontSize: "0.84rem" }}>
                    {item.last_error}
                  </div>
                )}

                <form className="stack-xs" onSubmit={(e) => handleValidateAndUpdate(e, item.provider)}>
                  <label className="stack-xs">
                    <span className="muted" style={{ fontSize: "0.84rem" }}>
                      Replace {item.label} API Key
                    </span>
                    <div className="cm-password-wrap">
                      <input
                        type={isShown ? "text" : "password"}
                        value={draft}
                        onChange={(e) =>
                          setDraftKeys((prev) => ({ ...prev, [item.provider]: e.target.value }))
                        }
                        placeholder={`Paste new ${item.label} key`}
                        autoComplete="off"
                        disabled={isBusy}
                      />
                      <button
                        type="button"
                        className="cm-password-toggle"
                        onClick={() =>
                          setShowKey((prev) => ({ ...prev, [item.provider]: !isShown }))
                        }
                      >
                        {isShown ? "Hide" : "Show"}
                      </button>
                    </div>
                  </label>

                  <div className="row-actions">
                    <button type="submit" className="button" disabled={isBusy || !draft.trim()}>
                      {isBusy ? "Validating..." : "Validate & Update"}
                    </button>
                    <button
                      type="button"
                      className="button button-secondary"
                      disabled={isBusy || !item.configured}
                      onClick={() => handleTestConnection(item.provider)}
                    >
                      Test Connection
                    </button>
                    {item.can_rollback && (
                      <button
                        type="button"
                        className="button button-secondary"
                        disabled={isBusy}
                        onClick={() => handleRollback(item.provider)}
                      >
                        Rollback ({item.previous_masked_key || "Prev"})
                      </button>
                    )}
                  </div>
                </form>
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}
