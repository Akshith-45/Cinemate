import { memo, useEffect, useMemo, useState } from "react";
import { fetchUserFollowing, searchUsers } from "../../api/socialApi";

function getConversationTitle(conv, currentUserId) {
  if (!conv) return "Conversation";
  if (conv.conversation_type === "group") {
    return conv.group_name || "Group Conversation";
  }
  const other = (conv.participants || []).find((p) => String(p.id) !== String(currentUserId));
  return other?.display_name || other?.username || "Direct Message";
}

function getConversationOnline(conv, currentUserId) {
  if (!conv || conv.conversation_type !== "direct") return false;
  const other = (conv.participants || []).find((p) => String(p.id) !== String(currentUserId));
  return Boolean(other?.online);
}

function DirectMessagesSidebar({
  currentUserId,
  conversations = [],
  activeConversationId,
  loading = false,
  error = "",
  onSelectConversation,
  onStartDirectConversation,
  onCreateGroupConversation,
  onRetryLoad,
}) {
  const [searchInput, setSearchInput] = useState("");
  const [searchResults, setSearchResults] = useState([]);
  const [searching, setSearching] = useState(false);
  const [friends, setFriends] = useState([]);
  const [showGroupForm, setShowGroupForm] = useState(false);
  const [groupName, setGroupName] = useState("");
  const [selectedIds, setSelectedIds] = useState([]);
  const [creatingGroup, setCreatingGroup] = useState(false);
  const [groupError, setGroupError] = useState("");

  useEffect(() => {
    if (!currentUserId) return undefined;
    const controller = new AbortController();
    fetchUserFollowing(currentUserId, { page: 1, limit: 20 }, { signal: controller.signal })
      .then((res) => {
        if (!controller.signal.aborted) {
          setFriends(res?.items || res?.users || []);
        }
      })
      .catch(() => {});
    return () => controller.abort();
  }, [currentUserId]);

  useEffect(() => {
    const q = searchInput.trim();
    if (!q) {
      setSearchResults([]);
      setSearching(false);
      return undefined;
    }
    let active = true;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setSearching(true);
      try {
        const res = await searchUsers({ query: q, page: 1, limit: 10 }, { signal: controller.signal });
        if (active && !controller.signal.aborted) {
          const items = (res?.items || res?.users || []).filter(
            (u) => String(u.id) !== String(currentUserId)
          );
          setSearchResults(items);
        }
      } catch {
        if (active) setSearchResults([]);
      } finally {
        if (active) setSearching(false);
      }
    }, 300);

    return () => {
      active = false;
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [searchInput, currentUserId]);

  const directConversations = useMemo(
    () => conversations.filter((c) => c.conversation_type === "direct"),
    [conversations]
  );
  const groupConversations = useMemo(
    () => conversations.filter((c) => c.conversation_type === "group"),
    [conversations]
  );

  function toggleGroupParticipant(uid) {
    setSelectedIds((prev) =>
      prev.includes(uid) ? prev.filter((id) => id !== uid) : [...prev, uid]
    );
  }

  async function handleCreateGroup(e) {
    e.preventDefault();
    if (!groupName.trim() || selectedIds.length === 0 || creatingGroup) return;
    setGroupError("");
    setCreatingGroup(true);
    try {
      await onCreateGroupConversation?.({
        groupName: groupName.trim(),
        participantIds: selectedIds,
      });
      setGroupName("");
      setSelectedIds([]);
      setShowGroupForm(false);
    } catch (err) {
      setGroupError(err?.message || "Failed to create group.");
    } finally {
      setCreatingGroup(false);
    }
  }

  return (
    <aside className="cm-chat-sidebar" aria-label="Direct messages and conversations">
      <div className="cm-sidebar-header">
        <h2>Messages</h2>
        <button
          type="button"
          className="button button-secondary cm-btn-compact"
          onClick={() => setShowGroupForm((v) => !v)}
        >
          {showGroupForm ? "Close" : "+ New Group"}
        </button>
      </div>

      <div className="cm-sidebar-search">
        <input
          type="search"
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
          placeholder="Search CineMate users..."
          aria-label="Search CineMate users"
        />
      </div>

      {showGroupForm && (
        <form className="cm-group-creator stack-xs" onSubmit={handleCreateGroup}>
          <input
            type="text"
            value={groupName}
            onChange={(e) => setGroupName(e.target.value)}
            placeholder="Group name (e.g., Nolan Fans)"
            aria-label="Group name"
            maxLength={80}
          />
          <p className="muted" style={{ fontSize: "0.76rem", margin: 0 }}>
            Select friends ({selectedIds.length} selected):
          </p>
          <div className="cm-group-picker-list">
            {friends.length === 0 ? (
              <span className="muted" style={{ fontSize: "0.76rem" }}>
                Follow friends or search users to add them.
              </span>
            ) : (
              friends.map((f) => {
                const fid = String(f.id || f._id);
                const checked = selectedIds.includes(fid);
                return (
                  <label key={fid} className="cm-group-picker-item">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleGroupParticipant(fid)}
                    />
                    <span>{f.display_name || f.username}</span>
                  </label>
                );
              })
            )}
          </div>
          {groupError && <span className="cm-inline-error">{groupError}</span>}
          <button
            type="submit"
            className="button cm-btn-compact"
            disabled={creatingGroup || !groupName.trim() || selectedIds.length === 0}
          >
            {creatingGroup ? "Creating..." : "Create Group"}
          </button>
        </form>
      )}

      <div className="cm-sidebar-scroll">
        {searchInput.trim() && (
          <div className="cm-sidebar-section">
            <div className="cm-sidebar-section-title">
              {searching ? "Searching users..." : "Search Results"}
            </div>
            {!searching && searchResults.length === 0 ? (
              <p className="muted cm-sidebar-empty">No matching users found.</p>
            ) : (
              searchResults.map((u) => (
                <button
                  key={u.id}
                  type="button"
                  className="cm-conv-item"
                  onClick={() => {
                    setSearchInput("");
                    onStartDirectConversation?.(u.id);
                  }}
                >
                  <div className="cm-conv-main">
                    <strong className="cm-conv-name">{u.display_name || u.username}</strong>
                    <span className="cm-conv-preview">@{u.username} · Start DM</span>
                  </div>
                </button>
              ))
            )}
          </div>
        )}

        {error && (
          <div className="alert alert-error cm-sidebar-alert" role="alert">
            <span>{error}</span>
            {onRetryLoad && (
              <button type="button" className="button button-secondary cm-btn-compact" onClick={onRetryLoad}>
                Retry
              </button>
            )}
          </div>
        )}

        {loading && conversations.length === 0 ? (
          <p className="muted cm-sidebar-empty">Loading conversations...</p>
        ) : (
          <>
            <div className="cm-sidebar-section">
              <div className="cm-sidebar-section-title">Direct Messages</div>
              {directConversations.length === 0 ? (
                <p className="muted cm-sidebar-empty">No direct messages yet.</p>
              ) : (
                directConversations.map((conv) => {
                  const title = getConversationTitle(conv, currentUserId);
                  const isOnline = getConversationOnline(conv, currentUserId);
                  const isActive = String(conv.id) === String(activeConversationId);
                  return (
                    <button
                      key={conv.id}
                      type="button"
                      className={`cm-conv-item ${isActive ? "is-active" : ""}`}
                      onClick={() => onSelectConversation?.(conv.id)}
                    >
                      <span
                        className={`cm-presence-dot ${isOnline ? "is-online" : ""}`}
                        aria-label={isOnline ? "Online" : "Offline"}
                      />
                      <div className="cm-conv-main">
                        <strong className="cm-conv-name">{title}</strong>
                        <span className="cm-conv-preview">
                          {conv.last_message?.preview || "No messages yet"}
                        </span>
                      </div>
                      {conv.unread_count > 0 && (
                        <span className="cm-unread-badge">{conv.unread_count}</span>
                      )}
                    </button>
                  );
                })
              )}
            </div>

            <div className="cm-sidebar-section">
              <div className="cm-sidebar-section-title">Group Conversations</div>
              {groupConversations.length === 0 ? (
                <p className="muted cm-sidebar-empty">No group conversations yet.</p>
              ) : (
                groupConversations.map((conv) => {
                  const isActive = String(conv.id) === String(activeConversationId);
                  return (
                    <button
                      key={conv.id}
                      type="button"
                      className={`cm-conv-item ${isActive ? "is-active" : ""}`}
                      onClick={() => onSelectConversation?.(conv.id)}
                    >
                      <span className="cm-group-avatar" aria-hidden="true">
                        {(conv.group_name || "G").slice(0, 2).toUpperCase()}
                      </span>
                      <div className="cm-conv-main">
                        <strong className="cm-conv-name">{conv.group_name || "Group"}</strong>
                        <span className="cm-conv-preview">
                          {conv.last_message?.preview || `${conv.participant_ids?.length || 0} members`}
                        </span>
                      </div>
                      {conv.unread_count > 0 && (
                        <span className="cm-unread-badge">{conv.unread_count}</span>
                      )}
                    </button>
                  );
                })
              )}
            </div>

            {friends.length > 0 && (
              <div className="cm-sidebar-section">
                <div className="cm-sidebar-section-title">Friends</div>
                {friends.slice(0, 8).map((f) => {
                  const fid = String(f.id || f._id);
                  return (
                    <button
                      key={fid}
                      type="button"
                      className="cm-conv-item"
                      onClick={() => onStartDirectConversation?.(fid)}
                    >
                      <div className="cm-conv-main">
                        <strong className="cm-conv-name">{f.display_name || f.username}</strong>
                        <span className="cm-conv-preview">Message @{f.username}</span>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </>
        )}
      </div>
    </aside>
  );
}

export default memo(DirectMessagesSidebar);
