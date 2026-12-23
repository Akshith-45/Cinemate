import { memo, useEffect, useMemo, useRef, useState } from "react";
import { fetchUserFollowing, searchUsers } from "../../api/socialApi";
import { formatConversationPreview } from "../../utils/chatPreview";

function getOtherParticipant(conv, currentUserId) {
  return (conv?.participants || []).find((p) => String(p.id) !== String(currentUserId)) || null;
}

function getConversationTitle(conv, currentUserId) {
  const other = getOtherParticipant(conv, currentUserId);
  return other?.display_name || (other?.username ? `@${other.username}` : "Direct Message");
}

function DirectMessagesSidebar({
  currentUserId,
  conversations = [],
  messageRequests = { incoming: [], outgoing: [] },
  activeConversationId,
  loading = false,
  error = "",
  onSelectConversation,
  onStartDirectConversation,
  onAcceptRequest,
  onDeclineRequest,
  onRetryLoad,
  focusSearchNonce = 0,
}) {
  const [dmTab, setDmTab] = useState("chats"); // chats | requests
  const [searchInput, setSearchInput] = useState("");
  const [searchResults, setSearchResults] = useState([]);
  const [searching, setSearching] = useState(false);
  const searchInputRef = useRef(null);

  useEffect(() => {
    if (focusSearchNonce > 0) {
      setDmTab("chats");
      searchInputRef.current?.focus();
    }
  }, [focusSearchNonce]);
  const [friends, setFriends] = useState([]);
  const [respondingId, setRespondingId] = useState("");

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
    () =>
      conversations.filter(
        (c) =>
          c.conversation_type === "direct" &&
          (!c.request_status || c.request_status === "accepted")
      ),
    [conversations]
  );

  const incomingRequests = messageRequests?.incoming || [];
  const outgoingRequests = messageRequests?.outgoing || [];
  const requestCount = incomingRequests.length;

  async function handleRespond(convId, action) {
    if (respondingId) return;
    setRespondingId(convId);
    try {
      if (action === "accept") {
        await onAcceptRequest?.(convId);
      } else {
        await onDeclineRequest?.(convId);
      }
    } finally {
      setRespondingId("");
    }
  }

  return (
    <aside className="cm-chat-sidebar" aria-label="Direct messages and requests">
      <div className="cm-sidebar-header" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
        <h2>Direct Messages</h2>
        <button
          type="button"
          className="button button-secondary cm-btn-compact"
          onClick={() => {
            setDmTab("chats");
            searchInputRef.current?.focus();
          }}
        >
          + New Message
        </button>
      </div>

      <div className="cm-comm-tabs" role="tablist" aria-label="Direct message views">
        <button
          type="button"
          role="tab"
          aria-selected={dmTab === "chats"}
          className={`cm-comm-tab ${dmTab === "chats" ? "is-active" : ""}`}
          onClick={() => setDmTab("chats")}
        >
          Chats ({directConversations.length})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={dmTab === "requests"}
          className={`cm-comm-tab ${dmTab === "requests" ? "is-active" : ""}`}
          onClick={() => setDmTab("requests")}
        >
          Requests {requestCount > 0 ? `(${requestCount})` : ""}
        </button>
      </div>

      <div className="cm-sidebar-search">
        <input
          ref={searchInputRef}
          type="search"
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
          placeholder="Search RAID users..."
          aria-label="Search RAID users"
        />
      </div>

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

        {dmTab === "requests" ? (
          <div className="stack-sm">
            <div className="cm-sidebar-section">
              <div className="cm-sidebar-section-title">Incoming Requests</div>
              {incomingRequests.length === 0 ? (
                <p className="muted cm-sidebar-empty">No incoming message requests.</p>
              ) : (
                incomingRequests.map((req) => {
                  const other = getOtherParticipant(req, currentUserId);
                  const busy = respondingId === req.id;
                  return (
                    <div key={req.id} className="cm-request-card">
                      <div className="cm-conv-main" onClick={() => onSelectConversation?.(req.id)}>
                        <strong className="cm-conv-name">
                          {other?.display_name || other?.username || "RAID User"}
                        </strong>
                        {other?.username && (
                          <span className="cm-conv-preview">@{other.username} · Pending request</span>
                        )}
                      </div>
                      <div className="row-actions" style={{ marginTop: "0.4rem" }}>
                        <button
                          type="button"
                          className="button cm-btn-compact"
                          disabled={busy}
                          onClick={() => handleRespond(req.id, "accept")}
                        >
                          Accept
                        </button>
                        <button
                          type="button"
                          className="button button-secondary cm-btn-compact"
                          disabled={busy}
                          onClick={() => handleRespond(req.id, "decline")}
                        >
                          Decline
                        </button>
                      </div>
                    </div>
                  );
                })
              )}
            </div>

            <div className="cm-sidebar-section">
              <div className="cm-sidebar-section-title">Outgoing Requests</div>
              {outgoingRequests.length === 0 ? (
                <p className="muted cm-sidebar-empty">No outgoing message requests.</p>
              ) : (
                outgoingRequests.map((req) => {
                  const other = getOtherParticipant(req, currentUserId);
                  return (
                    <button
                      key={req.id}
                      type="button"
                      className={`cm-conv-item ${String(req.id) === String(activeConversationId) ? "is-active" : ""}`}
                      onClick={() => onSelectConversation?.(req.id)}
                    >
                      <div className="cm-conv-main">
                        <strong className="cm-conv-name">
                          {other?.display_name || other?.username || "RAID User"}
                        </strong>
                        <span className="cm-conv-preview">
                          Status: {req.request_status === "declined" ? "Declined" : "Pending acceptance"}
                        </span>
                      </div>
                    </button>
                  );
                })
              )}
            </div>
          </div>
        ) : loading && conversations.length === 0 ? (
          <p className="muted cm-sidebar-empty">Loading conversations...</p>
        ) : (
          <>
            <div className="cm-sidebar-section">
              <div className="cm-sidebar-section-title">Conversations</div>
              {directConversations.length === 0 ? (
                <div className="stack-xs" style={{ padding: "0.5rem 0.25rem" }}>
                  <p className="muted cm-sidebar-empty" style={{ margin: 0 }}>
                    No direct messages yet. Search any RAID user above to start a conversation.
                  </p>
                  <button
                    type="button"
                    className="button button-secondary cm-btn-compact"
                    onClick={() => searchInputRef.current?.focus()}
                  >
                    Start a conversation
                  </button>
                </div>
              ) : (
                directConversations.map((conv) => {
                  const title = getConversationTitle(conv, currentUserId);
                  const other = getOtherParticipant(conv, currentUserId);
                  const isOnline = Boolean(other?.online);
                  const isActive = String(conv.id) === String(activeConversationId);
                  const preview = formatConversationPreview(conv);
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
                        <span className="cm-conv-preview">{preview || "No messages yet"}</span>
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
