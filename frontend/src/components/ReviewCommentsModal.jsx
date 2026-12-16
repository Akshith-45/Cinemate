import { useCallback, useEffect, useState } from "react";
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

  const loadComments = useCallback(async () => {
    if (!review?.id) return;
    setLoading(true);
    setError("");
    try {
      const res = await fetchReviewComments(review.id, { page: 1, limit: 50 });
      setComments(res?.data?.items || []);
    } catch (err) {
      setError(err.message || "Unable to load comments.");
    } finally {
      setLoading(false);
    }
  }, [review?.id]);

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
    if (!trimmed) return;
    setSubmitting(true);
    setError("");
    try {
      await createReviewComment(review.id, {
        body: trimmed,
        parent_comment_id: replyTo?.id || null,
      });
      setNewBody("");
      setReplyTo(null);
      await loadComments();
      onCommentsChanged?.(review.id, 1);
    } catch (err) {
      setError(err.message || "Unable to post comment.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleToggleLike(comment) {
    if (!isAuthenticated) return;
    try {
      const res = comment.liked_by_me
        ? await unlikeReviewComment(comment.id)
        : await likeReviewComment(comment.id);
      const updatedLikes = res?.data?.likes_count;
      const nextLiked = !comment.liked_by_me;
      setComments((prev) =>
        prev.map((c) => {
          if (c.id === comment.id) {
            return {
              ...c,
              liked_by_me: nextLiked,
              likes_count: typeof updatedLikes === "number" ? updatedLikes : c.likes_count,
            };
          }
          if (Array.isArray(c.replies)) {
            return {
              ...c,
              replies: c.replies.map((r) =>
                r.id === comment.id
                  ? {
                      ...r,
                      liked_by_me: nextLiked,
                      likes_count: typeof updatedLikes === "number" ? updatedLikes : r.likes_count,
                    }
                  : r
              ),
            };
          }
          return c;
        })
      );
    } catch (err) {
      setError(err.message || "Unable to update comment like.");
    }
  }

  async function handleDelete(commentId) {
    try {
      await deleteReviewComment(commentId);
      await loadComments();
      onCommentsChanged?.(review.id, -1);
    } catch (err) {
      setError(err.message || "Unable to delete comment.");
    }
  }

  return (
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
}
