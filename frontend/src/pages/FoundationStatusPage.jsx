import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { API_BASE_URL } from "../api/client";
import { useAuth } from "../context/AuthContext";
import {
  fetchBackendHealth,
  fetchConfigHealth,
  fetchDatabaseHealth,
} from "../api/healthApi";
import StatusCard from "../components/StatusCard";

const INITIAL_STATE = { loading: true, data: null, error: null };

async function runCheck(fetcher) {
  try {
    const response = await fetcher();
    return { loading: false, data: response.data, error: null };
  } catch (error) {
    return {
      loading: false,
      data: null,
      error: {
        code: error.code || "UNKNOWN_ERROR",
        message: error.message || "Request failed.",
      },
    };
  }
}

export default function FoundationStatusPage() {
  const { user } = useAuth();
  const [backend, setBackend] = useState(INITIAL_STATE);
  const [database, setDatabase] = useState(INITIAL_STATE);
  const [config, setConfig] = useState(INITIAL_STATE);

  const loadDiagnostics = useCallback(async () => {
    setBackend(INITIAL_STATE);
    setDatabase(INITIAL_STATE);
    setConfig(INITIAL_STATE);

    const [backendResult, databaseResult, configResult] = await Promise.all([
      runCheck(fetchBackendHealth),
      runCheck(fetchDatabaseHealth),
      runCheck(fetchConfigHealth),
    ]);

    setBackend(backendResult);
    setDatabase(databaseResult);
    setConfig(configResult);
  }, []);

  useEffect(() => {
    loadDiagnostics();
  }, [loadDiagnostics]);

  const isChecking = backend.loading || database.loading || config.loading;

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1>System Foundation Diagnostics</h1>
          <p className="muted">
            API Base URL: <code>{API_BASE_URL}</code>
          </p>
        </div>
        <div className="row-actions">
          {user?.role === "admin" && (
            <Link to="/admin" className="button button-secondary">
              Open Admin Dashboard
            </Link>
          )}
          <button
            type="button"
            className="button"
            onClick={loadDiagnostics}
            disabled={isChecking}
          >
            {isChecking ? "Checking..." : "Re-check Status"}
          </button>
        </div>
      </div>

      <div className="grid">
        <StatusCard title="Backend API (/api/health)" state={backend}>
          {backend.data && (
            <dl className="kv-list">
              <dt>Service</dt>
              <dd>{backend.data.service}</dd>
              <dt>Environment</dt>
              <dd>{backend.data.environment}</dd>
              <dt>Version</dt>
              <dd>{backend.data.version}</dd>
              <dt>Status</dt>
              <dd>{backend.data.status}</dd>
            </dl>
          )}
        </StatusCard>

        <StatusCard title="Database (/api/health/database)" state={database}>
          {database.data && (
            <dl className="kv-list">
              <dt>Database</dt>
              <dd>{database.data.database}</dd>
              <dt>Connected</dt>
              <dd>{String(database.data.connected)}</dd>
              <dt>Latency</dt>
              <dd>{database.data.latency_ms} ms</dd>
            </dl>
          )}
        </StatusCard>

        <StatusCard title="Safe Config (/api/health/config)" state={config}>
          {config.data && (
            <div className="stack-sm">
              <dl className="kv-list">
                <dt>Readiness</dt>
                <dd>{config.data.status}</dd>
                <dt>Target DB</dt>
                <dd>{config.data.database_name}</dd>
                <dt>Frontend Origin</dt>
                <dd>{config.data.frontend_url}</dd>
              </dl>
              {config.data.missing_required?.length > 0 && (
                <div className="alert alert-warn">
                  Missing core vars:{" "}
                  <code>{config.data.missing_required.join(", ")}</code>
                </div>
              )}
            </div>
          )}
        </StatusCard>
      </div>
    </div>
  );
}
