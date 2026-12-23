import { memo, useEffect, useMemo, useState } from "react";
import { fetchUserFollowing } from "../../api/socialApi";
import { formatConversationPreview } from "../../utils/chatPreview";

function GroupsSidebar({
  currentUserId,
  conversations = [],
  activeConversationId,
  loading = false,
  error = "",
  onSelectConversation,
  onCreateGroupConversation,
  onRetryLoad,
}) {
  const [friends, setFriends] = useState([]);
  const [showGroupForm, setShowGroupForm] = useState(false);
  const [groupName, setGroupName] = useState("");
  const [groupIcon, setGroupIcon] = useState("");
  const [selectedIds, setSelectedIds] = useState([]);
  const [creatingGroup, setCreatingGroup] = useState(false);
  const [groupError, setGroupError] = useState("");

  useEffect(() => {
    if (!currentUserId) return undefined;
    const controller = new AbortController();
    fetchUserFollowing(currentUserId, { page: 1, limit: 25 }, { signal: controller.signal })
      .then((res) => {
        if (!controller.signal.aborted) {
          setFriends(res?.items || res?.users || []);
        }
      })
      .catch(() => {});
    return () => controller.abort();
  }, [currentUserId]);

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
        groupIcon: groupIcon.trim() || null,
        participantIds: selectedIds,
      });
      setGroupName("");
      setGroupIcon("");
      setSelectedIds([]);
      setShowGroupForm(false);
    } catch (err) {
      setGroupError(err?.message || "Failed to create group.");
    } finally {
      setCreatingGroup(false);
    }
  }

  return (
    <aside className="cm-chat-sidebar" aria-label="Private group conversations">
      <div className="cm-sidebar-header">
        <h2>Groups</h2>
        <button
          type="button"
          className="button button-secondary cm-btn-compact"
          onClick={() => setShowGroupForm((v) => !v)}
        >
          {showGroupForm ? "Close" : "+ New Group"}
        </button>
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
          <input
            type="url"
            value={groupIcon}
            onChange={(e) => setGroupIcon(e.target.value)}
            placeholder="Group image URL (optional)"
            aria-label="Group image URL"
            maxLength={300}
          />
          <p className="muted" style={{ fontSize: "0.76rem", margin: 0 }}>
            Invite friends ({selectedIds.length} selected):
          </p>
          <div className="cm-group-picker-list">
            {friends.length === 0 ? (
              <span className="muted" style={{ fontSize: "0.76rem" }}>
                Follow friends to invite them to a private group.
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

        {loading && groupConversations.length === 0 ? (
          <p className="muted cm-sidebar-empty">Loading groups...</p>
        ) : (
          <div className="cm-sidebar-section">
            <div className="cm-sidebar-section-title">My Groups</div>
            {groupConversations.length === 0 ? (
              <p className="muted cm-sidebar-empty">
                No groups yet. Create a private group with friends!
              </p>
            ) : (
              groupConversations.map((conv) => {
                const isActive = String(conv.id) === String(activeConversationId);
                const preview = formatConversationPreview(conv);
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
                        {preview || `${conv.participant_ids?.length || 0} members`}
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
        )}
      </div>
    </aside>
  );
}

export default memo(GroupsSidebar);
