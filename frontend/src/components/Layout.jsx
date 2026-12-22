import { useEffect, useRef, useState } from "react";
import { Link, Navigate, Outlet, useLocation } from "react-router-dom";
import { fetchUnreadNotificationCount } from "../api/notificationApi";
import { useAuth } from "../context/AuthContext";
import OpeningSoundController from "./OpeningSoundController";

function isPathActive(pathname, match) {
  if (match === "/") {
    return pathname === "/" || pathname === "/discover";
  }
  if (match === "/admin") {
    return pathname === "/admin";
  }
  return pathname.startsWith(match);
}

export default function Layout() {
  const { user, isAuthenticated, signOut } = useAuth();
  const location = useLocation();
  const [unreadCount, setUnreadCount] = useState(0);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [moreMenuOpen, setMoreMenuOpen] = useState(false);
  const [viewportWidth, setViewportWidth] = useState(() =>
    typeof window !== "undefined" ? window.innerWidth : 1440
  );
  const moreRef = useRef(null);

  useEffect(() => {
    setMobileMenuOpen(false);
    setMoreMenuOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    function handleResize() {
      setViewportWidth(window.innerWidth);
    }
    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, []);

  useEffect(() => {
    if (!moreMenuOpen) return undefined;
    function handlePointerDown(event) {
      if (moreRef.current && !moreRef.current.contains(event.target)) {
        setMoreMenuOpen(false);
      }
    }
    function handleKeyDown(event) {
      if (event.key === "Escape") {
        setMoreMenuOpen(false);
      }
    }
    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [moreMenuOpen]);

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

  useEffect(() => {
    if (!isAuthenticated) return undefined;
    const handleUnreadUpdate = (event) => {
      const nextCount = Number(event?.detail?.unreadCount);
      if (Number.isFinite(nextCount)) setUnreadCount(Math.max(0, nextCount));
    };
    window.addEventListener("cinemate:notifications-updated", handleUnreadUpdate);
    return () => window.removeEventListener("cinemate:notifications-updated", handleUnreadUpdate);
  }, [isAuthenticated]);

  const primaryLinks = [
    { to: "/", label: "Discover", match: "/" },
    { to: "/genres", label: "Genres", match: "/genres" },
    { to: "/people", label: "People", match: "/people" },
    { to: "/collections", label: "Collections", match: "/collections" },
    { to: "/assistant", label: "AI Assistant", match: "/assistant" },
    ...(isAuthenticated
      ? [
          { to: "/feed", label: "Feed", match: "/feed" },
          { to: "/friends", label: "Find Friends", match: "/friends" },
          { to: "/messages", label: "Messages", match: "/messages" },
          { to: "/gist", label: "My Gist", match: "/gist" },
          { to: "/wrapped", label: "Wrapped", match: "/wrapped" },
          { to: "/achievements", label: "Achievements", match: "/achievements" },
          { to: "/battles", label: "Movie Battles", match: "/battles" },
        ]
      : []),
  ];

  // At standard desktop (>= 1120px), all primary links fit comfortably on Row 2 with no More button.
  // Between 900px and 1119px (compact laptop / landscape tablet), overflow trailing links into More.
  const isCompactDesktop = viewportWidth >= 900 && viewportWidth < 1120;
  const visibleRow2Links = isCompactDesktop ? primaryLinks.slice(0, 8) : primaryLinks;
  const overflowLinks = isCompactDesktop ? primaryLinks.slice(8) : [];
  const hasOverflowActive = overflowLinks.some((item) => isPathActive(location.pathname, item.match));

  const drawerLinks = [
    ...primaryLinks,
    { to: "/status", label: "System Status", match: "/status" },
    ...(isAuthenticated ? [{ to: "/profile", label: "Profile", match: "/profile" }] : []),
  ];

  if (isAuthenticated && user?.role === "admin") {
    return <Navigate to="/admin" replace />;
  }

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="container cm-header-shell">
          <div className="cm-header-row-1">
            <div className="cm-header-left">
              <Link to="/" className="cm-brand">
                <span className="cm-brand-mark" aria-hidden="true">CM</span>
                <span className="cm-brand-name">CineMate</span>
              </Link>
            </div>

            <div className="cm-header-right">
              {isAuthenticated ? (
                <>
                  <Link
                    to="/notifications"
                    className={`button button-secondary button-sm notif-nav-btn ${isPathActive(location.pathname, "/notifications") ? "is-active" : ""}`}
                    aria-label={`Notifications (${unreadCount} unread)`}
                  >
                    <span>Alerts</span>
                    {unreadCount > 0 && <span className="notif-badge">{unreadCount}</span>}
                  </Link>
                  <Link
                    to="/profile"
                    className={`cm-user-link ${isPathActive(location.pathname, "/profile") ? "is-active" : ""}`}
                    title={user.username ? `@${user.username}` : user.display_name}
                  >
                    {user.username ? `@${user.username}` : user.display_name}
                  </Link>
                  <button
                    type="button"
                    className="button button-secondary button-sm cm-logout-btn"
                    onClick={signOut}
                  >
                    Logout
                  </button>
                </>
              ) : (
                <Link to="/login" className="button button-sm cm-signin-btn">
                  Sign In
                </Link>
              )}
              <button
                type="button"
                className="cm-mobile-menu-btn"
                aria-expanded={mobileMenuOpen}
                aria-controls="cm-mobile-nav-drawer"
                onClick={() => setMobileMenuOpen((prev) => !prev)}
              >
                {mobileMenuOpen ? "Close" : "Menu"}
              </button>
            </div>
          </div>

          <nav className="cm-header-row-2 cm-nav-desktop" aria-label="Primary navigation">
            <div className="cm-nav-list">
              {visibleRow2Links.map((item) => (
                <Link
                  key={item.to}
                  to={item.to}
                  className={`cm-nav-link ${isPathActive(location.pathname, item.match) ? "is-active" : ""}`}
                >
                  {item.label}
                </Link>
              ))}
              {overflowLinks.length > 0 && (
                <div className="cm-nav-more" ref={moreRef}>
                  <button
                    type="button"
                    className={`cm-nav-link cm-nav-more-btn ${hasOverflowActive ? "is-active" : ""}`}
                    aria-expanded={moreMenuOpen}
                    aria-haspopup="menu"
                    onClick={() => setMoreMenuOpen((prev) => !prev)}
                  >
                    More &#9662;
                  </button>
                  {moreMenuOpen && (
                    <div className="cm-nav-more-menu" role="menu">
                      {overflowLinks.map((item) => (
                        <Link
                          key={item.to}
                          to={item.to}
                          role="menuitem"
                          className={`cm-nav-link ${isPathActive(location.pathname, item.match) ? "is-active" : ""}`}
                          onClick={() => setMoreMenuOpen(false)}
                        >
                          {item.label}
                        </Link>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          </nav>
        </div>

        {mobileMenuOpen && (
          <nav id="cm-mobile-nav-drawer" className="cm-mobile-drawer" aria-label="Mobile navigation">
            {drawerLinks.map((item) => (
              <Link
                key={item.to}
                to={item.to}
                className={`cm-nav-link ${isPathActive(location.pathname, item.match) ? "is-active" : ""}`}
              >
                {item.label}
              </Link>
            ))}
          </nav>
        )}
      </header>
      <main className="app-main container">
        <Outlet />
      </main>
      <footer className="app-footer container">
        <span>CineMate &middot; Movie Discovery, Authentication &amp; Security</span>
        <span className="cm-footer-links">
          <OpeningSoundController />
          <Link to="/status" className="cm-footer-link">System Status</Link>
        </span>
      </footer>
    </div>
  );
}
