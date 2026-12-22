import { memo } from "react";
import { Link } from "react-router-dom";

function NavigationRail({
  activeSection = "dm",
  onSelectSection,
  totalUnread = 0,
  joinedCommunities = [],
  activeCommunityId = "",
  onSelectCommunity,
}) {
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
        {totalUnread > 0 && (
          <span className="cm-rail-badge" aria-label={`${totalUnread} unread messages`}>
            {totalUnread > 99 ? "99+" : totalUnread}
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

      {joinedCommunities.length > 0 && (
        <div className="cm-rail-communities" aria-label="Joined communities">
          {joinedCommunities.map((comm) => (
            <button
              key={comm.id}
              type="button"
              className={`cm-rail-item ${
                activeSection === "community" && String(activeCommunityId) === String(comm.id)
                  ? "is-active"
                  : ""
              }`}
              onClick={() => onSelectCommunity?.(comm.id)}
              title={comm.name}
              aria-label={comm.name}
            >
              <span className="cm-rail-icon">{comm.icon || comm.name?.slice(0, 2)?.toUpperCase()}</span>
            </button>
          ))}
        </div>
      )}

      <div className="cm-rail-footer">
        <button
          type="button"
          className={`cm-rail-item cm-rail-action ${activeSection === "discover-communities" ? "is-active" : ""}`}
          onClick={() => onSelectSection?.("discover-communities")}
          title="Discover Communities"
          aria-label="Discover Communities"
        >
          <span className="cm-rail-icon">+</span>
        </button>
        <button
          type="button"
          className={`cm-rail-item cm-rail-action ${activeSection === "create-community" ? "is-active" : ""}`}
          onClick={() => onSelectSection?.("create-community")}
          title="Create Community"
          aria-label="Create Community"
        >
          <span className="cm-rail-icon">★</span>
        </button>
      </div>
    </nav>
  );
}

export default memo(NavigationRail);
