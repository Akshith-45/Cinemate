import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  createReviewComment,
  deleteReviewComment,
  fetchReviewComments,
  likeReviewComment,
  unlikeReviewComment,
} from "../api/reviewApi";
import { useAuth } from "../context/AuthContext";

function formatTimestamp(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      year: "numeric",
    });
  } catch {
    return "";
  }
}

export default function ReviewCommentsModal({ open, review, onClose, onCommentsChanged }) {
  const { user, isAuthenticated } = useAuth();
  const [comments, setComments] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [newBody, setNewBody] = useState("");
  const [replyTo, setReplyTo] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const submissionLock = useRef(false);

  const loadComments = useCallback(async (silent = false) => {
    if (!review?.id) return;
    if (!silent) setLoading(true);
    if (!silent) setError("");
    try {
      const res = await fetchReviewComments(review.id, { page: 1, limit: 50 });
      if (!open) return;
      setComments(res?.data?.items || []);
    } catch (err) {
      if (!silent) setError(err.message || "Unable to load comments.");
    } finally {
      if (!silent) setLoading(false);
    }
  }, [open, review?.id]);

  useEffect(() => {
    if (open && review?.id) {
      loadComments();
    } else {
      setComments([]);
      setNewBody("");
      setReplyTo(null);
      setError("");
    }
  }, [open, review?.id, loadComments]);

  if (!open || !review) return null;

  const isReviewOwner = user?.id && user.id === review.user_id;

  async function handlePost(event) {
    event.preventDefault();
    const trimmed = newBody.trim();
    if (!trimmed || submissionLock.current) return;
    submissionLock.current = true;
    setSubmitting(true);
    setError("");
    const tempId = `optimistic-${Date.now()}`;
    const optimisticComment = {
      id: tempId,
      body: trimmed,
      user_id: user?.id,
      author: {
        id: user?.id,
        username: user?.username,
        display_name: user?.display_name,
      },
      created_at: new Date().toISOString(),
      likes_count: 0,
      liked_by_me: false,
      replies: [],
    };
    setComments((prev) =>
      replyTo
        ? prev.map((comment) =>
            comment.id === replyTo.id
              ? { ...comment, replies: [...(comment.replies || []), optimisticComment] }
              : comment
          )
        : [optimisticComment, ...prev]
    );
    setNewBody("");
    setReplyTo(null);
    onCommentsChanged?.(review.id, 1);
    try {
      const res = await createReviewComment(review.id, {
        body: trimmed,
        parent_comment_id: replyTo?.id || null,
      });
      const created = res?.data?.comment;
      if (created) {
        setComments((prev) =>
          prev.map((comment) => {
            if (comment.id === tempId) return created;
            if (Array.isArray(comment.replies)) {
              return {
                ...comment,
                replies: comment.replies.map((reply) => (reply.id === tempId ? created : reply)),
              };
            }
            return comment;
          })
        );
      }
      void loadComments(true);
    } catch (err) {
      setComments((prev) =>
        prev
          .filter((comment) => comment.id !== tempId)
          .map((comment) => ({
            ...comment,
            replies: (comment.replies || []).filter((reply) => reply.id !== tempId),
          }))
      );
      onCommentsChanged?.(review.id, -1);
      setError(err.message || "Unable to post comment.");
    } finally {
      setSubmitting(false);
      submissionLock.current = false;
    }
  }

  async function handleToggleLike(comment) {
    if (!isAuthenticated) return;
    const previousLiked = Boolean(comment.liked_by_me);
    const previousCount = Number(comment.likes_count || 0);
    const nextLiked = !previousLiked;
    const nextCount = Math.max(0, previousCount + (nextLiked ? 1 : -1));
    setComments((prev) =>
      prev.map((c) => {
        if (c.id === comment.id) {
          return { ...c, liked_by_me: nextLiked, likes_count: nextCount };
        }
        if (Array.isArray(c.replies)) {
          return {
            ...c,
            replies: c.replies.map((r) =>
              r.id === comment.id
                ? { ...r, liked_by_me: nextLiked, likes_count: nextCount }
                : r
            ),
          };
        }
        return c;
      })
    );
    try {
      const res = comment.liked_by_me
        ? await unlikeReviewComment(comment.id)
        : await likeReviewComment(comment.id);
      const updatedLikes = res?.data?.likes_count;
      const confirmedLiked = !previousLiked;
      setComments((prev) =>
        prev.map((c) => {
          if (c.id === comment.id) {
            return {
              ...c,
              liked_by_me: confirmedLiked,
              likes_count: typeof updatedLikes === "number" ? updatedLikes : nextCount,
            };
          }
          if (Array.isArray(c.replies)) {
            return {
              ...c,
              replies: c.replies.map((r) =>
                r.id === comment.id
                  ? {
                      ...r,
                      liked_by_me: confirmedLiked,
                      likes_count: typeof updatedLikes === "number" ? updatedLikes : nextCount,
                    }
                  : r
              ),
            };
          }
          return c;
        })
      );
    } catch (err) {
      setComments((prev) =>
        prev.map((c) => {
          if (c.id === comment.id) {
            return { ...c, liked_by_me: previousLiked, likes_count: previousCount };
          }
          if (Array.isArray(c.replies)) {
            return {
              ...c,
              replies: c.replies.map((r) =>
                r.id === comment.id
                  ? { ...r, liked_by_me: previousLiked, likes_count: previousCount }
                  : r
              ),
            };
          }
          return c;
        })
      );
      setError(err.message || "Unable to update comment like.");
    }
  }

  async function handleDelete(commentId) {
    let removedCount = 0;
    setComments((prev) => {
      let nextCount = 0;
      const next = prev
        .map((comment) => {
          if (comment.id === commentId) {
            nextCount = 1 + (comment.replies || []).length;
            return null;
          }
          if (Array.isArray(comment.replies) && comment.replies.some((reply) => reply.id === commentId)) {
            nextCount = 1;
            return { ...comment, replies: comment.replies.filter((reply) => reply.id !== commentId) };
          }
          return comment;
        })
        .filter(Boolean);
      removedCount = nextCount;
      return next;
    });
    if (removedCount > 0) onCommentsChanged?.(review.id, -removedCount);
    try {
      await deleteReviewComment(commentId);
      void loadComments(true);
    } catch (err) {
      await loadComments(true);
      setError(err.message || "Unable to delete comment.");
    }
  }

  const modalContent = (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Review comments">
      <div className="modal-panel modal-panel-lg card stack">
        <div className="section-header">
          <div>
            <h2>Comments</h2>
            <small className="muted">
              {review.movie_snapshot?.title || `TMDB #${review.tmdb_id}`}
            </small>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close comments">
            &times;
          </button>
        </div>

        {error && (
          <div className="alert alert-error" role="alert">
            {error}
          </div>
        )}

        {isAuthenticated ? (
          <form className="stack-sm" onSubmit={handlePost}>
            {replyTo && (
              <div className="reply-banner">
                <span>
                  Replying to <strong>@{replyTo.author?.username || "user"}</strong>
                </span>
                <button
                  type="button"
                  className="button button-secondary button-sm"
                  onClick={() => setReplyTo(null)}
                >
                  Cancel Reply
                </button>
              </div>
            )}
            <div className="comment-compose-row">
              <input
                type="text"
                value={newBody}
                onChange={(e) => setNewBody(e.target.value)}
                placeholder={replyTo ? "Write a reply..." : "Add a comment..."}
                maxLength={1000}
                required
              />
              <button type="submit" className="button" disabled={submitting}>
                {submitting ? "Posting..." : "Post"}
              </button>
            </div>
          </form>
        ) : (
          <p className="muted">Sign in to post comments or replies.</p>
        )}

        <div className="comments-scroll stack-sm">
          {loading && <p className="muted">Loading comments...</p>}
          {!loading && comments.length === 0 && (
            <p className="muted">No comments yet. Start the conversation.</p>
          )}
          {!loading &&
            comments.map((comment) => {
              const canDelete = isReviewOwner || (user?.id && user.id === comment.user_id);
              return (
                <div key={comment.id} className="comment-item stack-sm">
                  <div className="comment-header">
                    <strong>
                      {comment.author?.display_name ||
                        (comment.author?.username ? `@${comment.author.username}` : "User")}
                    </strong>
                    <span className="muted">{formatTimestamp(comment.created_at)}</span>
                  </div>
                  <p className="comment-body">{comment.body}</p>
                  <div className="comment-actions">
                    <button
                      type="button"
                      className={`review-action-btn ${comment.liked_by_me ? "is-liked" : ""}`}
                      onClick={() => handleToggleLike(comment)}
                      disabled={!isAuthenticated}
                    >
                      {comment.liked_by_me ? "♥" : "♡"} {comment.likes_count ?? 0}
                    </button>
                    {isAuthenticated && (
                      <button
                        type="button"
                        className="review-action-btn"
                        onClick={() => setReplyTo(comment)}
                      >
                        Reply
                      </button>
                    )}
                    {canDelete && (
                      <button
                        type="button"
                        className="review-action-btn review-menu-item-danger"
                        onClick={() => handleDelete(comment.id)}
                      >
                        Delete
                      </button>
                    )}
                  </div>

                  {Array.isArray(comment.replies) && comment.replies.length > 0 && (
                    <div className="comment-replies stack-sm">
                      {comment.replies.map((reply) => {
                        const canDeleteReply = isReviewOwner || (user?.id && user.id === reply.user_id);
                        return (
                          <div key={reply.id} className="comment-reply-item stack-sm">
                            <div className="comment-header">
                              <strong>
                                {reply.author?.display_name ||
                                  (reply.author?.username ? `@${reply.author.username}` : "User")}
                              </strong>
                              <span className="muted">{formatTimestamp(reply.created_at)}</span>
                            </div>
                            <p className="comment-body">{reply.body}</p>
                            <div className="comment-actions">
                              <button
                                type="button"
                                className={`review-action-btn ${reply.liked_by_me ? "is-liked" : ""}`}
                                onClick={() => handleToggleLike(reply)}
                                disabled={!isAuthenticated}
                              >
                                {reply.liked_by_me ? "♥" : "♡"} {reply.likes_count ?? 0}
                              </button>
                              {canDeleteReply && (
                                <button
                                  type="button"
                                  className="review-action-btn review-menu-item-danger"
                                  onClick={() => handleDelete(reply.id)}
                                >
                                  Delete
                                </button>
                              )}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              );
            })}
        </div>
      </div>
    </div>
  );

  return typeof document !== "undefined" ? createPortal(modalContent, document.body) : modalContent;
}
