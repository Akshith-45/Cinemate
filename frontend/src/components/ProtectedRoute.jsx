import { Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

export default function ProtectedRoute({
  requireOnboarded = true,
  allowedRoles = null,
  loginPath = "/login",
}) {
  const { user, loading, isAuthenticated } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="card">
        <p className="muted">Verifying your session...</p>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to={loginPath} state={{ from: location }} replace />;
  }

  if (Array.isArray(allowedRoles) && allowedRoles.length > 0) {
    const userRole = user?.role || "user";
    if (!allowedRoles.includes(userRole)) {
      return <Navigate to={userRole === "admin" ? "/admin" : "/"} replace />;
    }
  }

  const isAdmin = user?.role === "admin";
  const needsOnboarding = !isAdmin && (!user?.onboarding_completed || !user?.username);
  if (requireOnboarded && needsOnboarding && location.pathname !== "/onboarding") {
    return <Navigate to="/onboarding" replace />;
  }

  return <Outlet />;
}
