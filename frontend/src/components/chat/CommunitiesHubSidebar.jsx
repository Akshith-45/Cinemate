import { memo } from "react";

function CommunitiesHubSidebar({
  joinedCommunities = [],
  activeCommunityId = "",
  communityTab = "discover", // discover | create
  onSelectCommunityTab,
  onSelectCommunity,
}) {
  return (
    <aside className="cm-chat-sidebar" aria-label="Communities navigation">
      <div className="cm-sidebar-header">
        <h2>Communities</h2>
      </div>

      <div className="cm-comm-tabs" role="tablist" aria-label="Community views">
        <button
          type="button"
          role="tab"
          aria-selected={communityTab === "discover"}
          className={`cm-comm-tab ${communityTab === "discover" ? "is-active" : ""}`}
          onClick={() => onSelectCommunityTab?.("discover")}
        >
          Discover
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={communityTab === "create"}
          className={`cm-comm-tab ${communityTab === "create" ? "is-active" : ""}`}
          onClick={() => onSelectCommunityTab?.("create")}
        >
          + Create
        </button>
      </div>

      <div className="cm-sidebar-scroll">
        <div className="cm-sidebar-section">
          <div className="cm-sidebar-section-title">
            My Communities ({joinedCommunities.length})
          </div>
          {joinedCommunities.length === 0 ? (
            <p className="muted cm-sidebar-empty">
              You haven&apos;t joined any communities yet. Discover or create one!
            </p>
          ) : (
            joinedCommunities.map((comm) => {
              const isActive = String(activeCommunityId) === String(comm.id);
              return (
                <button
                  key={comm.id}
                  type="button"
                  className={`cm-conv-item ${isActive ? "is-active" : ""}`}
                  onClick={() => onSelectCommunity?.(comm.id)}
                >
                  <span className="cm-group-avatar" aria-hidden="true">
                    {comm.icon || (comm.name || "C").slice(0, 2).toUpperCase()}
                  </span>
                  <div className="cm-conv-main">
                    <strong className="cm-conv-name">{comm.name}</strong>
                    <span className="cm-conv-preview">
                      {comm.visibility === "private" ? "Private" : "Public"} · {comm.member_count} members
                    </span>
                  </div>
                </button>
              );
            })
          )}
        </div>
      </div>
    </aside>
  );
}

export default memo(CommunitiesHubSidebar);
