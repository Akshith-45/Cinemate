import { memo } from "react";
import { Link } from "react-router-dom";

function NavigationRail({
  activeSection = "dm",
  onSelectSection,
  dmUnread = 0,
  groupUnread = 0,
  pendingRequestsCount = 0,
}) {
  const dmBadge = dmUnread + pendingRequestsCount;

  return (
    <nav className="cm-nav-rail" aria-label="Communication navigation">
      <Link to="/" className="cm-rail-item" title="CineMate Home" aria-label="CineMate Home">
        <span className="cm-rail-icon">CM</span>
      </Link>

      <div className="cm-rail-divider" aria-hidden="true" />

      <button
        type="button"
        className={`cm-rail-item ${activeSection === "dm" ? "is-active" : ""}`}
        onClick={() => onSelectSection?.("dm")}
        title="Direct Messages"
        aria-label="Direct Messages"
      >
        <span className="cm-rail-icon">DM</span>
        {dmBadge > 0 && (
          <span className="cm-rail-badge" aria-label={`${dmBadge} unread direct messages`}>
            {dmBadge > 99 ? "99+" : dmBadge}
          </span>
        )}
      </button>

      <button
        type="button"
        className={`cm-rail-item ${activeSection === "groups" ? "is-active" : ""}`}
        onClick={() => onSelectSection?.("groups")}
        title="Groups"
        aria-label="Groups"
      >
        <span className="cm-rail-icon">GP</span>
        {groupUnread > 0 && (
          <span className="cm-rail-badge" aria-label={`${groupUnread} unread group messages`}>
            {groupUnread > 99 ? "99+" : groupUnread}
          </span>
        )}
      </button>

      <button
        type="button"
        className={`cm-rail-item ${activeSection === "community" ? "is-active" : ""}`}
        onClick={() => onSelectSection?.("community")}
        title="Communities"
        aria-label="Communities"
      >
        <span className="cm-rail-icon">#</span>
      </button>
    </nav>
  );
}

export default memo(NavigationRail);
