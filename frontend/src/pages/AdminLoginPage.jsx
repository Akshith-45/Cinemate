import { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { loginAdminWithPassword } from "../api/authApi";
import { normalizeLoginIdentifier } from "../utils/loginIdentifier";
import { setCsrfToken } from "../api/client";
import { useAuth } from "../context/AuthContext";

export default function AdminLoginPage() {
  const { isAuthenticated, user, loading, setAuthenticatedUser } = useAuth();
  const navigate = useNavigate();

  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  if (loading) {
    return (
      <div className="card">
        <p className="muted">Checking active session...</p>
      </div>
    );
  }

  if (isAuthenticated && user?.role === "admin") {
    return <Navigate to="/admin" replace />;
  }

  if (isAuthenticated && user?.role !== "admin") {
    return <Navigate to="/" replace />;
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const res = await loginAdminWithPassword({
        identifier: normalizeLoginIdentifier(identifier),
        password,
      });
      const payload = res?.data || res;
      if (payload?.csrf_token) {
        setCsrfToken(payload.csrf_token);
      }
      setAuthenticatedUser(payload.user);
      navigate("/admin", { replace: true });
    } catch (err) {
      setError(err?.message || "Invalid administrator credentials.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="cm-auth-split">
      <aside className="cm-auth-hero">
        <div>
          <span className="cm-discover-kicker">Restricted Administration</span>
          <h2>CineMate Administration Console</h2>
          <p className="muted">
            Monitor real platform analytics, manage accounts, moderate community reviews, and audit system health.
          </p>
          <ul className="cm-auth-feature-list">
            <li>&#10022; Server-verified administrator RBAC</li>
            <li>&#10022; Live CineMate-only ratings &amp; user metrics</li>
            <li>&#10022; Immutable audit logging &amp; AI provider health</li>
          </ul>
        </div>
        <p className="muted" style={{ fontSize: "0.82rem", margin: 0 }}>
          Unauthorized access attempts are rejected and logged.
        </p>
      </aside>

      <section className="cm-auth-panel">
        <div className="stack-xs">
          <span className="badge">Restricted Access</span>
          <h1 style={{ margin: "0.25rem 0" }}>CineMate Admin Sign In</h1>
          <p className="muted" style={{ margin: 0 }}>
            Sign in with a verified administrator account to access platform controls.
          </p>
        </div>

        {error && (
          <div className="alert alert-error" role="alert">
            {error}
          </div>
        )}

        <form className="stack-sm" onSubmit={handleSubmit}>
          <label className="stack-xs">
            <span className="muted">Admin Username or Email *</span>
            <input
              type="text"
              value={identifier}
              onChange={(e) => setIdentifier(e.target.value)}
              placeholder="Admin username or email"
              autoComplete="username"
              required
            />
          </label>
          <label className="stack-xs">
            <span className="muted">Password *</span>
            <div className="cm-password-wrap">
              <input
                type={showPassword ? "text" : "password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Administrator password"
                autoComplete="current-password"
                required
              />
              <button
                type="button"
                className="cm-password-toggle"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? "Hide password" : "Show password"}
              >
                {showPassword ? "Hide" : "Show"}
              </button>
            </div>
          </label>
          <button type="submit" className="button" disabled={submitting}>
            {submitting ? "Verifying..." : "Sign In to Admin Dashboard"}
          </button>
        </form>

        <div className="auth-footer-links">
          <Link to="/login" className="nav-link">
            &larr; Back to Member Sign In
          </Link>
        </div>
      </section>
    </div>
  );
}
