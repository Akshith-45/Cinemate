import { useEffect, useState } from "react";
import { Link, Outlet, useLocation } from "react-router-dom";
import { fetchUnreadNotificationCount } from "../api/notificationApi";
import { useAuth } from "../context/AuthContext";

export default function Layout() {
  const { user, isAuthenticated, signOut } = useAuth();
  const location = useLocation();
  const [unreadCount, setUnreadCount] = useState(0);

  useEffect(() => {
    if (!isAuthenticated) {
      setUnreadCount(0);
      return;
    }
    const controller = new AbortController();
    fetchUnreadNotificationCount({ signal: controller.signal })
      .then((res) => {
        if (!controller.signal.aborted) {
          setUnreadCount(Number(res?.unread_count || 0));
        }
      })
      .catch(() => {});
    return () => controller.abort();
  }, [isAuthenticated, location.pathname]);

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="container header-inner">
          <div className="header-left">
            <Link to="/" className="brand">
              CineMate
            </Link>
            <nav className="nav-links" aria-label="Primary navigation">
              <Link to="/" className="nav-link">
                Discover
              </Link>
              <Link to="/genres" className="nav-link">
                Genres
              </Link>
              <Link to="/people" className="nav-link">
                People
              </Link>
              <Link to="/collections" className="nav-link">
                Collections
              </Link>
              {isAuthenticated && (
                <>
                  <Link to="/feed" className="nav-link">
                    Feed
                  </Link>
                  <Link to="/friends" className="nav-link">
                    Find Friends
                  </Link>
                  <Link to="/gist" className="nav-link">
                    My Gist
                  </Link>
                  <Link to="/wrapped" className="nav-link">
                    Wrapped
                  </Link>
                  <Link to="/achievements" className="nav-link">
                    Achievements
                  </Link>
                  <Link to="/battles" className="nav-link">
                    Movie Battles
                  </Link>
                </>
              )}
              <Link to="/status" className="nav-link">
                System Status
              </Link>
              {isAuthenticated && user?.role === "admin" && (
                <Link to="/admin" className="nav-link">
                  Admin
                </Link>
              )}
              {isAuthenticated && (
                <Link to="/profile" className="nav-link">
                  Profile
                </Link>
              )}
            </nav>
          </div>

          <div className="header-right">
            {isAuthenticated ? (
              <>
                <Link
                  to="/notifications"
                  className="button button-secondary notif-nav-btn"
                  aria-label={`Notifications (${unreadCount} unread)`}
                >
                  Alerts
                  {unreadCount > 0 && <span className="notif-badge">{unreadCount}</span>}
                </Link>
                <span className="muted user-chip">
                  {user.username ? `@${user.username}` : user.display_name}
                </span>
                <button type="button" className="button button-secondary" onClick={signOut}>
                  Logout
                </button>
              </>
            ) : (
              <Link to="/login" className="button">
                Sign In
              </Link>
            )}
          </div>
        </div>
      </header>
      <main className="app-main container">
        <Outlet />
      </main>
      <footer className="app-footer container">
        <span>CineMate &middot; Movie Discovery, Authentication &amp; Security</span>
      </footer>
    </div>
  );
}
