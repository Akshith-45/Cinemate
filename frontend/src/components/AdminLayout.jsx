import { Link, Outlet, useLocation } from "react-router-dom";
import RaidLogo from "./RaidLogo";
import { useAuth } from "../context/AuthContext";

export default function AdminLayout() {
  const { user, isAuthenticated, signOut } = useAuth();
  const location = useLocation();

  return (
    <div className="app-shell admin-app-shell">
      <header className="admin-header" data-testid="admin-header">
        <div className="container admin-header-inner">
          <div className="admin-header-left">
            <Link to="/admin" className="admin-brand">
              <RaidLogo size={24} />
            </Link>
            <span className="admin-header-badge">Admin</span>
            {isAuthenticated && user?.role === "admin" && (
              <nav className="admin-header-nav" aria-label="Administrator navigation">
                <Link
                  to="/admin"
                  className={`cm-nav-link ${location.pathname === "/admin" ? "is-active" : ""}`}
                >
                  Dashboard
                </Link>
                <Link
                  to="/admin/integrations"
                  className={`cm-nav-link ${location.pathname === "/admin/integrations" ? "is-active" : ""}`}
                >
                  API &amp; Integrations
                </Link>
              </nav>
            )}
          </div>

          <div className="admin-header-right">
            {isAuthenticated && user ? (
              <>
                <span className="admin-account-chip" title={user.email || user.username}>
                  {user.username ? `@${user.username}` : user.display_name || "Administrator"}
                </span>
                <button
                  type="button"
                  className="admin-logout-btn"
                  onClick={signOut}
                >
                  Logout
                </button>
              </>
            ) : (
              <Link to="/admin/login" className="admin-logout-btn">
                Admin Sign In
              </Link>
            )}
          </div>
        </div>
      </header>

      <main className="app-main container">
        <Outlet />
      </main>

      <footer className="app-footer container">
        <span>RAID &middot; Administration Console</span>
      </footer>
    </div>
  );
}
