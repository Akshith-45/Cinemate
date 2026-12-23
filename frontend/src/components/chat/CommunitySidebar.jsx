import { memo, useEffect, useState } from "react";
import {
  createCommunityChannel,
  deleteCommunity,
  deleteCommunityChannel,
  fetchCommunityMembers,
  fetchCommunityRequests,
  leaveCommunity,
  removeCommunityMember,
  reviewCommunityRequest,
  updateCommunity,
  updateCommunityMemberRole,
} from "../../api/communityApi";

function CommunitySidebar({
  community,
  currentUserId,
  activeChannelId,
  onSelectChannel,
  onCommunityUpdated,
  onCommunityLeftOrDeleted,
  onBackToCommunities,
}) {
  const [panelTab, setPanelTab] = useState("channels"); // channels | members | requests | settings
  const [members, setMembers] = useState([]);
  const [requests, setRequests] = useState([]);
  const [newChannelName, setNewChannelName] = useState("");
  const [newChannelDesc, setNewChannelDesc] = useState("");
  const [showNewChannel, setShowNewChannel] = useState(false);

  const [editName, setEditName] = useState(community?.name || "");
  const [editDesc, setEditDesc] = useState(community?.description || "");
  const [editVisibility, setEditVisibility] = useState(community?.visibility || "public");
  const [editCinebot, setEditCinebot] = useState(community?.cinebot_enabled !== false);
  const [confirmDeleteComm, setConfirmDeleteComm] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const isOwner = community?.my_role === "owner";
  const isStaff = community?.my_role === "owner" || community?.my_role === "moderator";

  useEffect(() => {
    setPanelTab("channels");
    setShowNewChannel(false);
    setConfirmDeleteComm(false);
    setError("");
    setEditName(community?.name || "");
    setEditDesc(community?.description || "");
    setEditVisibility(community?.visibility || "public");
    setEditCinebot(community?.cinebot_enabled !== false);
  }, [community?.id, community?.name, community?.description, community?.visibility, community?.cinebot_enabled]);

  useEffect(() => {
    if (!community?.id || panelTab !== "members") return undefined;
    const controller = new AbortController();
    fetchCommunityMembers(community.id, { signal: controller.signal })
      .then((res) => {
        if (!controller.signal.aborted) setMembers(res?.items || []);
      })
      .catch(() => {});
    return () => controller.abort();
  }, [community?.id, panelTab]);

  useEffect(() => {
    if (!community?.id || panelTab !== "requests" || !isStaff) return undefined;
    const controller = new AbortController();
    fetchCommunityRequests(community.id, { signal: controller.signal })
      .then((res) => {
        if (!controller.signal.aborted) setRequests(res?.items || []);
      })
      .catch(() => {});
    return () => controller.abort();
  }, [community?.id, panelTab, isStaff]);

  if (!community) return null;

  async function handleCreateChannel(e) {
    e.preventDefault();
    if (!newChannelName.trim() || busy) return;
    setBusy(true);
    setError("");
    try {
      const res = await createCommunityChannel(community.id, {
        name: newChannelName.trim(),
        description: newChannelDesc.trim(),
      });
      setNewChannelName("");
      setNewChannelDesc("");
      setShowNewChannel(false);
      await onCommunityUpdated?.(community.id, res?.channel?.id);
    } catch (err) {
      setError(err?.message || "Failed to create channel.");
    } finally {
      setBusy(false);
    }
  }

  async function handleDeleteChannel(channelId) {
    setBusy(true);
    setError("");
    try {
      await deleteCommunityChannel(community.id, channelId);
      await onCommunityUpdated?.(community.id);
    } catch (err) {
      setError(err?.message || "Failed to delete channel.");
    } finally {
      setBusy(false);
    }
  }

  async function handleReviewRequest(reqId, action) {
    setBusy(true);
    setError("");
    try {
      await reviewCommunityRequest(community.id, reqId, action);
      setRequests((prev) => prev.filter((r) => r.id !== reqId));
      await onCommunityUpdated?.(community.id);
    } catch (err) {
      setError(err?.message || "Failed to review request.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRoleChange(uid, role) {
    setBusy(true);
    setError("");
    try {
      await updateCommunityMemberRole(community.id, uid, role);
      setMembers((prev) => prev.map((m) => (m.user_id === uid ? { ...m, role } : m)));
    } catch (err) {
      setError(err?.message || "Failed to update role.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRemoveMember(uid) {
    setBusy(true);
    setError("");
    try {
      await removeCommunityMember(community.id, uid);
      setMembers((prev) => prev.filter((m) => m.user_id !== uid));
      await onCommunityUpdated?.(community.id);
    } catch (err) {
      setError(err?.message || "Failed to remove member.");
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveSettings(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const payload = isOwner
        ? {
            name: editName.trim(),
            description: editDesc.trim(),
            visibility: editVisibility,
            cinebot_enabled: editCinebot,
          }
        : { cinebot_enabled: editCinebot };
      await updateCommunity(community.id, payload);
      await onCommunityUpdated?.(community.id);
    } catch (err) {
      setError(err?.message || "Failed to update community.");
    } finally {
      setBusy(false);
    }
  }

  async function handleLeave() {
    setBusy(true);
    setError("");
    try {
      await leaveCommunity(community.id);
      onCommunityLeftOrDeleted?.(community.id);
    } catch (err) {
      setError(err?.message || "Failed to leave community.");
    } finally {
      setBusy(false);
    }
  }

  async function handleDeleteCommunity() {
    setBusy(true);
    setError("");
    try {
      await deleteCommunity(community.id);
      onCommunityLeftOrDeleted?.(community.id);
    } catch (err) {
      setError(err?.message || "Failed to delete community.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <aside className="cm-chat-sidebar" aria-label={`${community.name} channels`}>
      <div className="cm-sidebar-header">
        <div style={{ minWidth: 0 }}>
          {onBackToCommunities && (
            <button
              type="button"
              className="cm-msg-action-btn"
              onClick={onBackToCommunities}
              style={{ marginBottom: "0.2rem", paddingLeft: 0 }}
            >
              ← All Communities
            </button>
          )}
          <h2 className="cm-conv-name">{community.name}</h2>
          <span className="muted" style={{ fontSize: "0.74rem" }}>
            {community.visibility === "private" ? "Private" : "Public"} · {community.member_count} members
          </span>
        </div>
        {!isOwner && (
          <button type="button" className="button button-secondary cm-btn-compact" disabled={busy} onClick={handleLeave}>
            Leave
          </button>
        )}
      </div>

      <div className="cm-comm-tabs" role="tablist">
        <button
          type="button"
          className={`cm-comm-tab ${panelTab === "channels" ? "is-active" : ""}`}
          onClick={() => setPanelTab("channels")}
        >
          Channels
        </button>
        <button
          type="button"
          className={`cm-comm-tab ${panelTab === "members" ? "is-active" : ""}`}
          onClick={() => setPanelTab("members")}
        >
          Members
        </button>
        {isStaff && (
          <button
            type="button"
            className={`cm-comm-tab ${panelTab === "requests" ? "is-active" : ""}`}
            onClick={() => setPanelTab("requests")}
          >
            Requests
          </button>
        )}
        {isStaff && (
          <button
            type="button"
            className={`cm-comm-tab ${panelTab === "settings" ? "is-active" : ""}`}
            onClick={() => setPanelTab("settings")}
          >
            Settings
          </button>
        )}
      </div>

      {error && <div className="cm-inline-error" style={{ padding: "0.4rem 0.75rem" }}>{error}</div>}

      <div className="cm-sidebar-scroll">
        {panelTab === "channels" && (
          <div className="cm-sidebar-section">
            <div className="cm-sidebar-section-header">
              <span className="cm-sidebar-section-title">Text Channels</span>
              {isStaff && (
                <button
                  type="button"
                  className="cm-msg-action-btn"
                  onClick={() => setShowNewChannel((v) => !v)}
                >
                  {showNewChannel ? "Close" : "+ Add"}
                </button>
              )}
            </div>

            {showNewChannel && isStaff && (
              <form className="cm-group-creator stack-xs" onSubmit={handleCreateChannel}>
                <input
                  type="text"
                  value={newChannelName}
                  onChange={(e) => setNewChannelName(e.target.value)}
                  placeholder="channel-name"
                  aria-label="New channel name"
                  maxLength={40}
                />
                <input
                  type="text"
                  value={newChannelDesc}
                  onChange={(e) => setNewChannelDesc(e.target.value)}
                  placeholder="Description (optional)"
                  aria-label="New channel description"
                  maxLength={240}
                />
                <button type="submit" className="button cm-btn-compact" disabled={busy || !newChannelName.trim()}>
                  Create Channel
                </button>
              </form>
            )}

            {(community.channels || []).map((ch) => {
              const isActive = String(ch.id) === String(activeChannelId);
              return (
                <div key={ch.id} className={`cm-conv-item ${isActive ? "is-active" : ""}`}>
                  <button
                    type="button"
                    className="cm-channel-select-btn"
                    onClick={() => onSelectChannel?.(ch)}
                  >
                    <span># {ch.name}</span>
                  </button>
                  {isStaff && (community.channels || []).length > 1 && (
                    <button
                      type="button"
                      className="cm-msg-action-btn is-danger"
                      onClick={() => handleDeleteChannel(ch.id)}
                      aria-label={`Delete channel ${ch.name}`}
                    >
                      ×
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        )}

        {panelTab === "members" && (
          <div className="cm-sidebar-section stack-xs">
            {members.map((m) => (
              <div key={m.user_id} className="cm-comm-member-card">
                <div style={{ minWidth: 0 }}>
                  <strong className="cm-conv-name">{m.user?.display_name || m.user?.username || "User"}</strong>
                  <span className="muted" style={{ fontSize: "0.74rem" }}>{m.role}</span>
                </div>
                <div className="cm-comm-member-actions">
                  {isOwner && String(m.user_id) !== String(currentUserId) && m.role !== "owner" && (
                    <button
                      type="button"
                      className="cm-msg-action-btn"
                      onClick={() => handleRoleChange(m.user_id, m.role === "moderator" ? "member" : "moderator")}
                    >
                      {m.role === "moderator" ? "Demote" : "Make Mod"}
                    </button>
                  )}
                  {isStaff &&
                    String(m.user_id) !== String(currentUserId) &&
                    m.role !== "owner" &&
                    !(community.my_role === "moderator" && m.role === "moderator") && (
                      <button
                        type="button"
                        className="cm-msg-action-btn is-danger"
                        onClick={() => handleRemoveMember(m.user_id)}
                      >
                        Remove
                      </button>
                    )}
                </div>
              </div>
            ))}
          </div>
        )}

        {panelTab === "requests" && isStaff && (
          <div className="cm-sidebar-section stack-xs">
            {requests.length === 0 ? (
              <p className="muted cm-sidebar-empty">No pending membership requests.</p>
            ) : (
              requests.map((r) => (
                <div key={r.id} className="cm-comm-member-card">
                  <span>{r.user?.display_name || r.user?.username || "User"}</span>
                  <div className="cm-comm-member-actions">
                    <button
                      type="button"
                      className="button cm-btn-compact"
                      onClick={() => handleReviewRequest(r.id, "approve")}
                    >
                      Approve
                    </button>
                    <button
                      type="button"
                      className="button button-secondary cm-btn-compact"
                      onClick={() => handleReviewRequest(r.id, "reject")}
                    >
                      Reject
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        )}

        {panelTab === "settings" && isStaff && (
          <form className="stack-sm" style={{ padding: "0.35rem" }} onSubmit={handleSaveSettings}>
            {isOwner && (
              <>
                <input
                  type="text"
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  aria-label="Community name"
                  maxLength={80}
                />
                <textarea
                  rows={3}
                  value={editDesc}
                  onChange={(e) => setEditDesc(e.target.value)}
                  aria-label="Community description"
                  maxLength={500}
                />
                <select
                  value={editVisibility}
                  onChange={(e) => setEditVisibility(e.target.value)}
                  aria-label="Community visibility"
                >
                  <option value="public">Public</option>
                  <option value="private">Private</option>
                </select>
              </>
            )}
            <label style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem", fontSize: "0.84rem" }}>
              <input
                type="checkbox"
                checked={editCinebot}
                onChange={(e) => setEditCinebot(e.target.checked)}
              />
              Enable CineBot Assistant
            </label>
            <button type="submit" className="button cm-btn-compact" disabled={busy}>
              Save Settings
            </button>
            {isOwner && (!confirmDeleteComm ? (
              <button
                type="button"
                className="button button-secondary cm-btn-compact"
                onClick={() => setConfirmDeleteComm(true)}
              >
                Delete Community
              </button>
            ) : (
              <button
                type="button"
                className="button cm-btn-compact"
                style={{ background: "#dc2626" }}
                onClick={handleDeleteCommunity}
              >
                Confirm Delete Community
              </button>
            ))}
          </form>
        )}
      </div>
    </aside>
  );
}

export default memo(CommunitySidebar);
