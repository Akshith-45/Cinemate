import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { fetchConversations, sendChatMessage } from "../api/chatApi";
import { fetchJoinedCommunities } from "../api/communityApi";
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
  const [conversations, setConversations] = useState([]);
  const [communities, setCommunities] = useState([]);
  const [loading, setLoading] = useState(false);
  const [selectedDestId, setSelectedDestId] = useState("");
  const [note, setNote] = useState("");
  const [sending, setSending] = useState(false);
  const [sentConvId, setSentConvId] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!isOpen) return undefined;
    setSentConvId("");
    setError("");
    setNote("");
    setLoading(true);
    Promise.all([
      fetchConversations({ page: 1, limit: 25 }).catch(() => ({ items: [] })),
      fetchJoinedCommunities().catch(() => ({ items: [] })),
    ])
      .then(([convRes, commRes]) => {
        const convs = convRes?.items || [];
        const comms = commRes?.items || [];
        setConversations(convs);
        setCommunities(comms);
        if (convs[0]) {
          setSelectedDestId(convs[0].id);
        } else if (comms[0]?.channels?.[0]) {
          setSelectedDestId(comms[0].channels[0].id);
        }
      })
      .finally(() => setLoading(false));
    return undefined;
  }, [isOpen]);

  if (!isOpen) return null;

  const attachment = {
    type: mediaType === "tv" ? "tv" : "movie",
    tmdb_id: Number(tmdbId),
    media_type: mediaType === "tv" ? "tv" : "movie",
    title,
    poster_path: posterPath,
    release_date: releaseDate,
    release_year: releaseYear,
    genres: (genres || []).slice(0, 2).map((g) => (typeof g === "string" ? g : g?.name)).filter(Boolean),
    detail_path: mediaType === "tv" ? `/tv/${tmdbId}` : `/movies/${tmdbId}`,
  };

  async function handleShareToChat(e) {
    e.preventDefault();
    if (!selectedDestId || sending) return;
    setSending(true);
    setError("");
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

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label={`Share ${title}`}>
      <div className="modal-panel stack" style={{ maxWidth: 460, width: "92vw", padding: "1.25rem" }}>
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
        ) : (
          <form className="stack-sm" onSubmit={handleShareToChat}>
            <label className="stack-xs">
              <span>Destination (DM, Group, or Community Channel)</span>
              <select
                value={selectedDestId}
                onChange={(e) => setSelectedDestId(e.target.value)}
                disabled={loading}
              >
                <option value="">Select destination...</option>
                {conversations.map((c) => {
                  const label =
                    c.conversation_type === "group"
                      ? `Group: ${c.group_name}`
                      : `DM: ${(c.participants || []).map((p) => p.display_name || p.username).join(", ")}`;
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
              <button type="submit" className="button" disabled={sending || !selectedDestId}>
                {sending ? "Sharing..." : "Send in CineMate"}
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
}
