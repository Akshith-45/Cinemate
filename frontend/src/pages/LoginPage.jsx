import { useCallback, useState } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import GoogleLoginButton from "../components/GoogleLoginButton";
import { useAuth } from "../context/AuthContext";

export default function LoginPage() {
  const { isAuthenticated, user, loading, setAuthenticatedUser } = useAuth();
  const [errorMessage, setErrorMessage] = useState("");
  const navigate = useNavigate();
  const location = useLocation();

  const handleSuccess = useCallback(
    (data) => {
      setErrorMessage("");
      setAuthenticatedUser(data.user);
      if (!data.user?.onboarding_completed || !data.user?.username) {
        navigate("/onboarding", { replace: true });
        return;
      }
      const nextPath = location.state?.from?.pathname || "/profile";
      navigate(nextPath, { replace: true });
    },
    [location.state, navigate, setAuthenticatedUser]
  );

  const handleError = useCallback((message) => {
    setErrorMessage(message);
  }, []);

  if (loading) {
    return (
      <div className="card">
        <p className="muted">Checking active session...</p>
      </div>
    );
  }

  if (isAuthenticated) {
    if (!user?.onboarding_completed || !user?.username) {
      return <Navigate to="/onboarding" replace />;
    }
    return <Navigate to="/profile" replace />;
  }

  return (
    <div className="auth-wrapper">
      <section className="card stack">
        <div>
          <h1>Sign in to CineMate</h1>
          <p className="muted">
            Continue with your verified Google account. Sessions use secure HttpOnly cookies.
          </p>
        </div>

        {errorMessage && (
          <div className="alert alert-error" role="alert">
            {errorMessage}
          </div>
        )}

        <GoogleLoginButton onSuccess={handleSuccess} onError={handleError} />
      </section>
    </div>
  );
}
