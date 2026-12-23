import { useCallback, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import {
  confirmPasswordReset,
  loginWithPassword,
  registerWithPassword,
  requestPasswordReset,
} from "../api/authApi";
import { normalizeLoginIdentifier } from "../utils/loginIdentifier";
import { setCsrfToken } from "../api/client";
import GoogleLoginButton from "../components/GoogleLoginButton";
import RaidLogo from "../components/RaidLogo";
import { useAuth } from "../context/AuthContext";
import { useOptionalToast } from "../context/ToastContext";

export default function LoginPage() {
  const { isAuthenticated, user, loading, setAuthenticatedUser } = useAuth();
  const { toastSuccess, toastError } = useOptionalToast();
  const [mode, setMode] = useState("login"); // "login" | "register" | "reset"
  const [errorMessage, setErrorMessage] = useState("");
  const [statusMessage, setStatusMessage] = useState("");
  const [submitting, setSubmitting] = useState(false);

  // Login fields
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [showLoginPassword, setShowLoginPassword] = useState(false);

  // Register fields
  const [regDisplayName, setRegDisplayName] = useState("");
  const [regUsername, setRegUsername] = useState("");
  const [regEmail, setRegEmail] = useState("");
  const [regPassword, setRegPassword] = useState("");
  const [regConfirmPassword, setRegConfirmPassword] = useState("");
  const [showRegPassword, setShowRegPassword] = useState(false);
  const [showRegConfirmPassword, setShowRegConfirmPassword] = useState(false);

  // Reset fields
  const [resetIdentifier, setResetIdentifier] = useState("");
  const [resetToken, setResetToken] = useState("");
  const [resetNewPassword, setResetNewPassword] = useState("");
  const [showResetPassword, setShowResetPassword] = useState(false);
  const [resetRequested, setResetRequested] = useState(false);

  const navigate = useNavigate();
  const location = useLocation();

  const handleSuccess = useCallback(
    (data, toastMessage = "Signed in successfully.") => {
      setErrorMessage("");
      setStatusMessage("");
      if (data?.csrf_token) {
        setCsrfToken(data.csrf_token);
      }
      setAuthenticatedUser(data.user);
      toastSuccess(toastMessage, { dedupeKey: "auth-login-success" });
      if (data.user?.role === "admin") {
        navigate("/admin", { replace: true });
        return;
      }
      if (!data.user?.onboarding_completed || !data.user?.username) {
        navigate("/onboarding", { replace: true });
        return;
      }
      const nextPath = location.state?.from?.pathname || "/profile";
      navigate(nextPath, { replace: true });
    },
    [location.state, navigate, setAuthenticatedUser, toastSuccess]
  );

  const handleError = useCallback(
    (message) => {
      setErrorMessage(message);
      toastError(message);
    },
    [toastError]
  );

  async function handlePasswordLogin(e) {
    e.preventDefault();
    setErrorMessage("");
    setStatusMessage("");
    setSubmitting(true);
    try {
      const res = await loginWithPassword({
        identifier: normalizeLoginIdentifier(identifier),
        password,
      });
      handleSuccess(res.data || res, "Signed in successfully.");
    } catch (err) {
      const msg = err?.message || "Unable to sign in.";
      setErrorMessage(msg);
      toastError(msg);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRegister(e) {
    e.preventDefault();
    setErrorMessage("");
    setStatusMessage("");
    if (regPassword !== regConfirmPassword) {
      setErrorMessage("Passwords do not match.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await registerWithPassword({
        display_name: regDisplayName.trim() || regUsername.trim(),
        username: regUsername.trim(),
        email: regEmail.trim(),
        password: regPassword,
      });
      handleSuccess(res.data || res, "Account created! Welcome to RAID.");
    } catch (err) {
      const fieldErrors = err?.errors ? Object.values(err.errors).join(" ") : "";
      const msg = fieldErrors || err?.message || "Unable to create account.";
      setErrorMessage(msg);
      toastError(msg);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRequestReset(e) {
    e.preventDefault();
    setErrorMessage("");
    setStatusMessage("");
    setSubmitting(true);
    try {
      const res = await requestPasswordReset(normalizeLoginIdentifier(resetIdentifier));
      const payload = res?.data || res;
      setResetRequested(true);
      if (payload?.dev_reset_token) {
        setResetToken(payload.dev_reset_token);
        setStatusMessage(
          "Reset token generated for local development. Enter your new password below."
        );
      } else {
        setStatusMessage(
          res?.message ||
            "If an active account matches, password reset instructions have been generated."
        );
      }
    } catch (err) {
      setErrorMessage(err?.message || "Unable to request password reset.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleConfirmReset(e) {
    e.preventDefault();
    setErrorMessage("");
    setStatusMessage("");
    setSubmitting(true);
    try {
      const res = await confirmPasswordReset(resetToken.trim(), resetNewPassword);
      setStatusMessage(res?.message || "Password updated. You can now sign in.");
      setMode("login");
      setPassword("");
      setResetToken("");
      setResetNewPassword("");
      setResetRequested(false);
    } catch (err) {
      const fieldErrors = err?.errors ? Object.values(err.errors).join(" ") : "";
      setErrorMessage(fieldErrors || err?.message || "Unable to reset password.");
    } finally {
      setSubmitting(false);
    }
  }

  if (loading) {
    return (
      <div className="card">
        <p className="muted">Checking active session...</p>
      </div>
    );
  }

  if (isAuthenticated) {
    if (user?.role === "admin") {
      return <Navigate to="/admin" replace />;
    }
    if (!user?.onboarding_completed || !user?.username) {
      return <Navigate to="/onboarding" replace />;
    }
    return <Navigate to="/profile" replace />;
  }

  return (
    <div className="cm-auth-split">
      <aside className="cm-auth-hero">
        <div className="stack-sm">
          <div className="cm-brand">
            <RaidLogo size={28} />
          </div>
          <h2 className="cm-auth-tagline">R.A.I.D into the world of cinema</h2>
        </div>
        <span className="muted" style={{ fontSize: "0.8rem" }}>
          RAID
        </span>
      </aside>

      <section className="cm-auth-panel">
        <div>
          <h1 style={{ margin: "0 0 0.35rem" }}>Sign in to RAID</h1>
          <p className="muted" style={{ margin: 0 }}>
            Access your watchlist, reviews, and movie battles.
          </p>
        </div>

        <div className="pill-row" role="tablist" aria-label="Authentication mode">
          <button
            type="button"
            role="tab"
            aria-selected={mode === "login"}
            className={`pill ${mode === "login" ? "pill-active" : ""}`}
            onClick={() => {
              setMode("login");
              setErrorMessage("");
            }}
          >
            Sign In
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "register"}
            className={`pill ${mode === "register" ? "pill-active" : ""}`}
            onClick={() => {
              setMode("register");
              setErrorMessage("");
            }}
          >
            Create Account
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "reset"}
            className={`pill ${mode === "reset" ? "pill-active" : ""}`}
            onClick={() => {
              setMode("reset");
              setErrorMessage("");
            }}
          >
            Reset Password
          </button>
        </div>

        {errorMessage && (
          <div className="alert alert-error" role="alert">
            {errorMessage}
          </div>
        )}

        {statusMessage && (
          <div className="alert alert-success" role="status">
            {statusMessage}
          </div>
        )}

        {mode === "login" && (
          <form className="stack-sm" onSubmit={handlePasswordLogin}>
            <label className="stack-xs">
              <span className="muted">Username or Email</span>
              <input
                type="text"
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                placeholder="e.g. cinephile or you@example.com"
                autoComplete="username"
                required
              />
            </label>
            <label className="stack-xs">
              <span className="muted">Password *</span>
              <div className="cm-password-wrap">
                <input
                  type={showLoginPassword ? "text" : "password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your password"
                  autoComplete="current-password"
                  required
                />
                <button
                  type="button"
                  className="cm-password-toggle"
                  onClick={() => setShowLoginPassword((prev) => !prev)}
                  aria-label={showLoginPassword ? "Hide password" : "Show password"}
                >
                  {showLoginPassword ? "Hide" : "Show"}
                </button>
              </div>
            </label>
            <button type="submit" className="button" disabled={submitting}>
              {submitting ? "Signing in..." : "Sign In"}
            </button>
          </form>
        )}

        {mode === "register" && (
          <form className="stack-sm" onSubmit={handleRegister}>
            <label className="stack-xs">
              <span className="muted">Display Name</span>
              <input
                type="text"
                value={regDisplayName}
                onChange={(e) => setRegDisplayName(e.target.value)}
                placeholder="Your name"
                maxLength={50}
              />
            </label>
            <label className="stack-xs">
              <span className="muted">Username</span>
              <input
                type="text"
                value={regUsername}
                onChange={(e) => setRegUsername(e.target.value)}
                placeholder="3–20 letters, numbers, or _"
                autoComplete="username"
                required
              />
            </label>
            <label className="stack-xs">
              <span className="muted">Email</span>
              <input
                type="email"
                value={regEmail}
                onChange={(e) => setRegEmail(e.target.value)}
                placeholder="you@example.com"
                autoComplete="email"
                required
              />
            </label>
            <label className="stack-xs">
              <span className="muted">Password (8+ chars, letter + number) *</span>
              <div className="cm-password-wrap">
                <input
                  type={showRegPassword ? "text" : "password"}
                  value={regPassword}
                  onChange={(e) => setRegPassword(e.target.value)}
                  placeholder="Create a strong password"
                  autoComplete="new-password"
                  required
                />
                <button
                  type="button"
                  className="cm-password-toggle"
                  onClick={() => setShowRegPassword((prev) => !prev)}
                  aria-label={showRegPassword ? "Hide password" : "Show password"}
                >
                  {showRegPassword ? "Hide" : "Show"}
                </button>
              </div>
            </label>
            <label className="stack-xs">
              <span className="muted">Confirm Password *</span>
              <div className="cm-password-wrap">
                <input
                  type={showRegConfirmPassword ? "text" : "password"}
                  value={regConfirmPassword}
                  onChange={(e) => setRegConfirmPassword(e.target.value)}
                  placeholder="Repeat your password"
                  autoComplete="new-password"
                  required
                />
                <button
                  type="button"
                  className="cm-password-toggle"
                  onClick={() => setShowRegConfirmPassword((prev) => !prev)}
                  aria-label={showRegConfirmPassword ? "Hide confirm password" : "Show confirm password"}
                >
                  {showRegConfirmPassword ? "Hide" : "Show"}
                </button>
              </div>
            </label>
            <button type="submit" className="button" disabled={submitting}>
              {submitting ? "Creating account..." : "Create Account"}
            </button>
          </form>
        )}

        {mode === "reset" && (
          <div className="stack">
            <form className="stack-sm" onSubmit={handleRequestReset}>
              <label className="stack-xs">
                <span className="muted">Email or Username</span>
                <input
                  type="text"
                  value={resetIdentifier}
                  onChange={(e) => setResetIdentifier(e.target.value)}
                  placeholder="Enter your email or username"
                  required
                />
              </label>
              <button type="submit" className="button button-secondary" disabled={submitting}>
                {submitting ? "Requesting..." : "Request Reset Token"}
              </button>
            </form>

            {resetRequested && (
              <form className="stack-sm" onSubmit={handleConfirmReset}>
                <label className="stack-xs">
                  <span className="muted">Reset Token</span>
                  <input
                    type="text"
                    value={resetToken}
                    onChange={(e) => setResetToken(e.target.value)}
                    placeholder="Paste your reset token"
                    required
                  />
                </label>
                <label className="stack-xs">
                  <span className="muted">New Password (8+ chars, letter + number) *</span>
                  <div className="cm-password-wrap">
                    <input
                      type={showResetPassword ? "text" : "password"}
                      value={resetNewPassword}
                      onChange={(e) => setResetNewPassword(e.target.value)}
                      placeholder="Enter new password"
                      autoComplete="new-password"
                      required
                    />
                    <button
                      type="button"
                      className="cm-password-toggle"
                      onClick={() => setShowResetPassword((prev) => !prev)}
                      aria-label={showResetPassword ? "Hide new password" : "Show new password"}
                    >
                      {showResetPassword ? "Hide" : "Show"}
                    </button>
                  </div>
                </label>
                <button type="submit" className="button" disabled={submitting}>
                  {submitting ? "Updating..." : "Set New Password"}
                </button>
              </form>
            )}
          </div>
        )}

        <div className="auth-divider">
          <span>or</span>
        </div>

        <GoogleLoginButton onSuccess={handleSuccess} onError={handleError} />

        <div className="auth-footer-links">
          <Link to="/admin/login" className="nav-link">
            Administrator Sign In &rarr;
          </Link>
        </div>
      </section>
    </div>
  );
}
