import { memo, useState } from "react";
import CompactAttachment from "./CompactAttachment";
import PollMessageCard from "./PollMessageCard";

const QUICK_REACTIONS = ["🔥", "❤️", "😭", "💀", "🎬", "👍"];

function formatTime(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  } catch {
    return "";
  }
}

function MessageBubble({
  message,
  currentUserId,
  replyTarget,
  canModerate = false,
  giphyMediaById = null,
  resolvingGiphyIds = null,
  onReply,
  onReact,
  onEdit,
  onDelete,
  onRetryOptimistic,
  onVotePoll,
}) {
  const [showReactions, setShowReactions] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const isOwn = String(message.sender_id) === String(currentUserId);
  const isDeleted = Boolean(message.is_deleted);
  const isOptimistic = Boolean(message._optimistic);
  const isFailed = Boolean(message._failed);
  const canEdit = isOwn && !isDeleted && !isOptimistic;
  const canDelete = (isOwn || canModerate) && !isDeleted && !isOptimistic;

  const senderName =
    message.sender?.display_name || message.sender?.username || (isOwn ? "You" : "CineMate User");
  const reactions = Object.entries(message.reactions || {}).filter(
    ([, users]) => Array.isArray(users) && users.length > 0
  );

  return (
    <article
      className={`cm-msg-row ${isOwn ? "is-own" : "is-other"} ${isOptimistic ? "is-optimistic" : ""}`}
      data-testid={`message-bubble-${message.id}`}
    >
      <div className={`cm-msg-bubble ${isOwn ? "is-own" : "is-other"} ${isFailed ? "is-failed" : ""}`}>
        <header className="cm-msg-header">
          <strong className="cm-msg-sender">{senderName}</strong>
          <span className="cm-msg-time">
            {formatTime(message.created_at)}
            {message.is_edited && !isDeleted && <em className="cm-msg-edited"> · edited</em>}
          </span>
        </header>

        {replyTarget && !isDeleted && (
          <div className="cm-msg-reply-quote">
            <span className="cm-msg-reply-author">
              {replyTarget.sender?.display_name || replyTarget.sender?.username || "Message"}:
            </span>{" "}
            <span>{replyTarget.is_deleted ? "Deleted message" : replyTarget.content || "Attachment"}</span>
          </div>
        )}

        {isDeleted ? (
          <p className="cm-msg-deleted-text">This message was deleted.</p>
        ) : message.poll ? (
          <PollMessageCard poll={message.poll} onVote={onVotePoll} />
        ) : (
          <>
            {message.content && <p className="cm-msg-text">{message.content}</p>}
            {Array.isArray(message.attachments) && message.attachments.length > 0 && (
              <div className="cm-msg-attachments">
                {message.attachments.map((att, idx) => (
                  <CompactAttachment
                    key={`${att.type}-${att.tmdb_id || att.provider_id || att.url || idx}`}
                    attachment={att}
                    resolvedGif={
                      att.type === "gif" && giphyMediaById
                        ? giphyMediaById[att.provider_id] || null
                        : undefined
                    }
                    gifResolving={Boolean(
                      att.type === "gif" &&
                        att.provider_id &&
                        resolvingGiphyIds?.[att.provider_id]
                    )}
                  />
                ))}
              </div>
            )}
          </>
        )}

        {isFailed && (
          <div className="cm-msg-failed-bar">
            <span>Failed to send</span>
            {onRetryOptimistic && (
              <button
                type="button"
                className="cm-msg-action-btn"
                onClick={() => onRetryOptimistic(message)}
              >
                Retry
              </button>
            )}
          </div>
        )}

        {!isDeleted && reactions.length > 0 && (
          <div className="cm-msg-reactions">
            {reactions.map(([emoji, users]) => {
              const reactedByMe = users.includes(String(currentUserId));
              return (
                <button
                  key={emoji}
                  type="button"
                  className={`cm-reaction-pill ${reactedByMe ? "is-active" : ""}`}
                  onClick={() => onReact?.(message, emoji)}
                  aria-label={`React ${emoji} (${users.length})`}
                >
                  <span>{emoji}</span>
                  <span>{users.length}</span>
                </button>
              );
            })}
          </div>
        )}

        {!isDeleted && !isOptimistic && (
          <div className="cm-msg-actions">
            <button
              type="button"
              className="cm-msg-action-btn"
              onClick={() => setShowReactions((v) => !v)}
              aria-label="Add reaction"
            >
              React
            </button>
            <button
              type="button"
              className="cm-msg-action-btn"
              onClick={() => onReply?.(message)}
              aria-label="Reply to message"
            >
              Reply
            </button>
            {canEdit && (
              <button
                type="button"
                className="cm-msg-action-btn"
                onClick={() => onEdit?.(message)}
                aria-label="Edit message"
              >
                Edit
              </button>
            )}
            {canDelete && !confirmDelete && (
              <button
                type="button"
                className="cm-msg-action-btn is-danger"
                onClick={() => setConfirmDelete(true)}
                aria-label="Delete message"
              >
                Delete
              </button>
            )}
            {canDelete && confirmDelete && (
              <span className="cm-msg-confirm-delete">
                <button
                  type="button"
                  className="cm-msg-action-btn is-danger"
                  onClick={() => {
                    setConfirmDelete(false);
                    onDelete?.(message);
                  }}
                >
                  Confirm Delete
                </button>
                <button
                  type="button"
                  className="cm-msg-action-btn"
                  onClick={() => setConfirmDelete(false)}
                >
                  Cancel
                </button>
              </span>
            )}
          </div>
        )}

        {showReactions && !isDeleted && (
          <div className="cm-reaction-picker" role="group" aria-label="Quick reactions">
            {QUICK_REACTIONS.map((emoji) => (
              <button
                key={emoji}
                type="button"
                className="cm-reaction-choice"
                onClick={() => {
                  setShowReactions(false);
                  onReact?.(message, emoji);
                }}
              >
                {emoji}
              </button>
            ))}
          </div>
        )}
      </div>
    </article>
  );
}

export default memo(MessageBubble);
