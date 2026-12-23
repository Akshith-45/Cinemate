import { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";
import {
  createOrGetDirectConversation,
  fetchConversations,
  sendChatMessage,
} from "../api/chatApi";
import { fetchJoinedCommunities } from "../api/communityApi";
import { searchUsers } from "../api/socialApi";
import { useAuth } from "../context/AuthContext";
import CompactAttachment from "./chat/CompactAttachment";

export default function ShareMediaModal({
  isOpen,
  onClose,
  tmdbId,
  mediaType = "movie",
  title,
  posterPath = null,
  releaseDate = "",
  releaseYear = "",
  genres = [],
}) {
  const { user } = useAuth();
  const currentUserId = user?.id || "";

  const [conversations, setConversations] = useState([]);
  const [communities, setCommunities] = useState([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [selectedDestId, setSelectedDestId] = useState("");
  const [recipientQuery, setRecipientQuery] = useState("");
  const [userResults, setUserResults] = useState([]);
  const [searchingUsers, setSearchingUsers] = useState(false);
  const [selectedNewUser, setSelectedNewUser] = useState(null);
  const [note, setNote] = useState("");
  const [sending, setSending] = useState(false);
  const [sentConvId, setSentConvId] = useState("");
  const [requestNotice, setRequestNotice] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!isOpen) return undefined;
    setSentConvId("");
    setRequestNotice("");
    setError("");
    setLoadError("");
    setNote("");
    setRecipientQuery("");
    setUserResults([]);
    setSelectedNewUser(null);
    setLoading(true);

    let active = true;
    Promise.all([
      fetchConversations({ page: 1, limit: 30 }),
      fetchJoinedCommunities(),
    ])
      .then(([convRes, commRes]) => {
        if (!active) return;
        const convs = convRes?.items || [];
        const comms = commRes?.items || [];
        setConversations(convs);
        setCommunities(comms);
        const firstAuthorized =
          convs.find(
            (c) =>
              c.conversation_type !== "direct" ||
              !c.request_status ||
              c.request_status === "accepted"
          ) || convs[0];
        if (firstAuthorized) {
          setSelectedDestId(firstAuthorized.id);
        } else if (comms[0]?.channels?.[0]) {
          setSelectedDestId(comms[0].channels[0].id);
        } else {
          setSelectedDestId("");
        }
      })
      .catch((err) => {
        if (!active) return;
        setLoadError(err?.message || "Unable to load destinations right now.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return undefined;
    function handleKeyDown(e) {
      if (e.key === "Escape") onClose?.();
    }
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  useEffect(() => {
    const q = recipientQuery.trim();
    if (!isOpen || !q) {
      setUserResults([]);
      setSearchingUsers(false);
      return undefined;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setSearchingUsers(true);
      try {
        const res = await searchUsers({ query: q, page: 1, limit: 8 }, { signal: controller.signal });
        if (!controller.signal.aborted) {
          setUserResults(
            (res?.items || res?.users || []).filter(
              (u) => String(u.id) !== String(currentUserId)
            )
          );
        }
      } catch {
        if (!controller.signal.aborted) setUserResults([]);
      } finally {
        if (!controller.signal.aborted) setSearchingUsers(false);
      }
    }, 250);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [isOpen, recipientQuery, currentUserId]);

  const selectedConv = useMemo(
    () => conversations.find((c) => String(c.id) === String(selectedDestId)) || null,
    [conversations, selectedDestId]
  );

  const selectedDmStatus =
    selectedConv?.conversation_type === "direct"
      ? selectedConv.request_status || "accepted"
      : null;

  if (!isOpen) return null;

  const attachment = {
    type: mediaType === "tv" ? "tv" : "movie",
    tmdb_id: Number(tmdbId),
    media_type: mediaType === "tv" ? "tv" : "movie",
    title,
    poster_path: posterPath,
    release_date: releaseDate,
    release_year: releaseYear,
    genres: (genres || [])
      .slice(0, 2)
      .map((g) => (typeof g === "string" ? g : g?.name))
      .filter(Boolean),
    detail_path: mediaType === "tv" ? `/tv/${tmdbId}` : `/movies/${tmdbId}`,
  };

  async function handleShareToChat(e) {
    e.preventDefault();
    if (sending) return;
    setError("");
    setRequestNotice("");

    if (selectedNewUser) {
      setSending(true);
      try {
        const res = await createOrGetDirectConversation(selectedNewUser.id);
        const conv = res?.conversation;
        if (!conv) throw new Error("Unable to create message request.");
        const status = conv.request_status || "accepted";
        if (status === "accepted") {
          await sendChatMessage(conv.id, {
            content: note.trim(),
            attachments: [attachment],
          });
          setSentConvId(conv.id);
        } else if (status === "pending") {
          setRequestNotice(
            `Message request sent to ${selectedNewUser.display_name || selectedNewUser.username}. Attachments can be sent once they accept.`
          );
        } else {
          setError("This user declined your message request.");
        }
      } catch (err) {
        setError(err?.message || "Failed to send message request.");
      } finally {
        setSending(false);
      }
      return;
    }

    if (!selectedDestId) return;
    if (selectedDmStatus === "pending") {
      setError("Message request is still pending acceptance before sharing attachments.");
      return;
    }
    if (selectedDmStatus === "declined") {
      setError("This message request was declined.");
      return;
    }

    setSending(true);
    try {
      await sendChatMessage(selectedDestId, {
        content: note.trim(),
        attachments: [attachment],
      });
      setSentConvId(selectedDestId);
    } catch (err) {
      setError(err?.message || "Failed to share title.");
    } finally {
      setSending(false);
    }
  }

  async function handleNativeShare() {
    if (typeof navigator === "undefined" || typeof navigator.share !== "function") return;
    try {
      await navigator.share({
        title: `${title} on CineMate`,
        text: `Check out ${title} on CineMate!`,
        url: window.location.href,
      });
    } catch {
      // User cancelled native share
    }
  }

  const hasDestinations =
    conversations.length > 0 || communities.some((c) => (c.channels || []).length > 0);

  const modalContent = (
    <div
      className="modal-backdrop cm-share-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label={`Share ${title}`}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose?.();
      }}
    >
      <div className="modal-panel stack" style={{ maxWidth: 480, width: "92vw", padding: "1.25rem" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <h3 style={{ margin: 0 }}>Share {mediaType === "tv" ? "TV Show" : "Movie"}</h3>
          <button type="button" className="button button-secondary cm-btn-compact" onClick={onClose}>
            Close
          </button>
        </div>

        <CompactAttachment attachment={attachment} />

        {sentConvId ? (
          <div className="stack-sm">
            <div className="alert">Shared to conversation!</div>
            <div className="row-actions">
              <Link to={`/messages/${sentConvId}`} className="button" onClick={onClose}>
                Open Conversation
              </Link>
              <button type="button" className="button button-secondary" onClick={onClose}>
                Done
              </button>
            </div>
          </div>
        ) : requestNotice ? (
          <div className="stack-sm">
            <div className="alert">{requestNotice}</div>
            <div className="row-actions">
              <Link to="/messages" className="button" onClick={onClose}>
                View Message Requests
              </Link>
              <button type="button" className="button button-secondary" onClick={onClose}>
                Done
              </button>
            </div>
          </div>
        ) : (
          <form className="stack-sm" onSubmit={handleShareToChat}>
            {loading && <p className="muted" style={{ margin: 0 }}>Loading destinations...</p>}
            {loadError && <span className="cm-inline-error">{loadError}</span>}

            <label className="stack-xs">
              <span>Existing Conversation (DM, Group, or Community Channel)</span>
              <select
                value={selectedDestId}
                onChange={(e) => {
                  setSelectedDestId(e.target.value);
                  setSelectedNewUser(null);
                  setError("");
                }}
                disabled={loading || !hasDestinations}
              >
                <option value="">
                  {hasDestinations ? "Select destination..." : "No existing conversations yet"}
                </option>
                {conversations.map((c) => {
                  const dmStatus =
                    c.conversation_type === "direct" && c.request_status && c.request_status !== "accepted"
                      ? ` (${c.request_status})`
                      : "";
                  const others = (c.participants || []).filter(
                    (p) => String(p.id) !== String(currentUserId)
                  );
                  const label =
                    c.conversation_type === "group"
                      ? `Group: ${c.group_name}`
                      : `DM: ${others.map((p) => p.display_name || p.username).join(", ") || "User"}${dmStatus}`;
                  return (
                    <option key={c.id} value={c.id}>
                      {label}
                    </option>
                  );
                })}
                {communities.flatMap((comm) =>
                  (comm.channels || []).map((ch) => (
                    <option key={ch.id} value={ch.id}>
                      {comm.name} · #{ch.name}
                    </option>
                  ))
                )}
              </select>
            </label>

            <div className="stack-xs">
              <label htmlFor="share-user-search">Or send a Message Request to a new user</label>
              <input
                id="share-user-search"
                type="search"
                value={recipientQuery}
                onChange={(e) => setRecipientQuery(e.target.value)}
                placeholder="Search CineMate users..."
                aria-label="Search user to share with"
              />
              {searchingUsers && <span className="muted" style={{ fontSize: "0.78rem" }}>Searching users...</span>}
              {userResults.length > 0 && (
                <div className="cm-attach-results-list" style={{ maxHeight: 130, overflowY: "auto" }}>
                  {userResults.map((u) => (
                    <button
                      key={u.id}
                      type="button"
                      className={`cm-attach-result-item ${selectedNewUser?.id === u.id ? "is-active" : ""}`}
                      onClick={() => {
                        setSelectedNewUser(u);
                        setSelectedDestId("");
                        setUserResults([]);
                        setRecipientQuery("");
                        setError("");
                      }}
                    >
                      <span>{u.display_name || u.username}</span>
                      <span className="muted" style={{ fontSize: "0.75rem" }}>@{u.username}</span>
                    </button>
                  ))}
                </div>
              )}
              {selectedNewUser && (
                <div className="cm-composer-banner">
                  <span>
                    New recipient: <strong>{selectedNewUser.display_name || selectedNewUser.username}</strong> (requires Message Request acceptance)
                  </span>
                  <button
                    type="button"
                    className="cm-msg-action-btn"
                    onClick={() => setSelectedNewUser(null)}
                  >
                    Clear
                  </button>
                </div>
              )}
            </div>

            {selectedDmStatus === "pending" && (
              <span className="muted" style={{ fontSize: "0.8rem" }}>
                This DM is awaiting request acceptance. Attachments unlock once accepted.
              </span>
            )}
            {selectedDmStatus === "declined" && (
              <span className="cm-inline-error">This message request was declined.</span>
            )}

            <label className="stack-xs">
              <span>Message (optional)</span>
              <input
                type="text"
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="YOU HAVE TO WATCH THIS!"
                maxLength={500}
              />
            </label>

            {error && <span className="cm-inline-error">{error}</span>}

            <div className="row-actions">
              <button
                type="submit"
                className="button"
                disabled={
                  sending ||
                  (!selectedDestId && !selectedNewUser) ||
                  selectedDmStatus === "pending" ||
                  selectedDmStatus === "declined"
                }
              >
                {sending
                  ? "Sending..."
                  : selectedNewUser
                    ? "Send Message Request"
                    : "Send in CineMate"}
              </button>
              {typeof navigator !== "undefined" && typeof navigator.share === "function" && (
                <button type="button" className="button button-secondary" onClick={handleNativeShare}>
                  Device Share
                </button>
              )}
            </div>
          </form>
        )}
      </div>
    </div>
  );

  if (typeof document !== "undefined" && document.body) {
    return createPortal(modalContent, document.body);
  }
  return modalContent;
}
