import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  createReview,
  deleteReview,
  fetchMediaReviews,
  likeReview,
  unlikeReview,
  updateReview,
} from "../api/reviewApi";
import { useAuth } from "../context/AuthContext";
import ReviewCommentsModal from "./ReviewCommentsModal";
import ReviewFormModal from "./ReviewFormModal";
import VerdictBadge from "./VerdictBadge";
import { formatNumericDate } from "../utils/dateFormat";

function formatDate(iso) {
  return formatNumericDate(iso, "");
}

export default function MovieReviewsSection({
  tmdbId,
  mediaType = "movie",
  movieTitle = "",
  isUpcoming = false,
  releaseDateLabel = "",
  initialCommentsReviewId = "",
}) {
  const { user, isAuthenticated } = useAuth();
  const [reviews, setReviews] = useState([]);
  const [totalCount, setTotalCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [formOpen, setFormOpen] = useState(false);
  const [editingReview, setEditingReview] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState("");
  const [commentsReview, setCommentsReview] = useState(null);

  const loadReviews = useCallback(async ({ forceRefresh = false } = {}) => {
    setLoading(true);
    setError("");
    try {
      const res = await fetchMediaReviews(
        tmdbId,
        { media_type: mediaType, page: 1, limit: 20 },
        { forceRefresh }
      );
      setReviews(res?.data?.items || []);
      setTotalCount(res?.data?.total_count || 0);
    } catch (err) {
      setError(err.message || "Unable to load reviews.");
    } finally {
      setLoading(false);
    }
  }, [tmdbId, mediaType]);

  useEffect(() => {
    loadReviews();
  }, [loadReviews]);

  useEffect(() => {
    if (!initialCommentsReviewId || loading) return;
    const target = reviews.find((review) => review.id === initialCommentsReviewId);
    if (target) setCommentsReview(target);
  }, [initialCommentsReviewId, loading, reviews]);

  const myActiveReview = user?.id ? reviews.find((r) => r.user_id === user.id) : null;

  async function handleSaveReview(payload) {
    if (submitting) return;
    setSubmitting(true);
    setFormError("");
    try {
      if (editingReview) {
        await updateReview(editingReview.id, payload);
      } else {
        await createReview(tmdbId, { ...payload, media_type: mediaType });
      }
      setFormOpen(false);
      setEditingReview(null);
      await loadReviews({ forceRefresh: true });
    } catch (err) {
      const msg = err?.message || "Unable to save review.";
      if (err?.status === 409 || /already reviewed/i.test(msg)) {
        await loadReviews({ forceRefresh: true });
        setFormError("You already have an active review for this title. Edit your existing review instead.");
      } else {
        setFormError(msg);
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDelete(review) {
    try {
      await deleteReview(review.id);
      await loadReviews({ forceRefresh: true });
    } catch (err) {
      setError(err.message || "Unable to delete review.");
    }
  }

  async function handleToggleLike(review) {
    if (!isAuthenticated) return;
    try {
      const res = review.liked_by_me
        ? await unlikeReview(review.id)
        : await likeReview(review.id);
      const nextCount = res?.data?.likes_count;
      setReviews((prev) =>
        prev.map((item) =>
          item.id === review.id
            ? {
                ...item,
                liked_by_me: !review.liked_by_me,
                likes_count: typeof nextCount === "number" ? nextCount : item.likes_count,
              }
            : item
        )
      );
    } catch (err) {
      setError(err.message || "Unable to update like.");
    }
  }

  return (
    <section className="card stack">
      <div className="section-header">
        <div>
          <h2>Reviews ({totalCount})</h2>
        </div>
        {isAuthenticated ? (
          myActiveReview ? (
            <button
              type="button"
              className="button button-secondary"
              onClick={() => {
                setEditingReview(myActiveReview);
                setFormError("");
                setFormOpen(true);
              }}
            >
              Edit Your Review
            </button>
          ) : isUpcoming ? (
            <span className="muted" style={{ fontSize: "0.85rem" }}>
              Reviews unlock after release{releaseDateLabel ? ` (${releaseDateLabel})` : ""}.
            </span>
          ) : (
            <button
              type="button"
              className="button"
              onClick={() => {
                setEditingReview(null);
                setFormError("");
                setFormOpen(true);
              }}
            >
              Write a Review
            </button>
          )
        ) : (
          <Link to="/login" className="button button-secondary">
            Sign in to Review
          </Link>
        )}
      </div>

      {loading && <p className="muted">Loading reviews...</p>}
      {!loading && error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}
      {!loading && !error && reviews.length === 0 && (
        <p className="muted">No reviews yet. Be the first to share your verdict.</p>
      )}

      {!loading && !error && reviews.length > 0 && (
        <div className="stack-sm">
          {reviews.map((review) => {
            const isOwn = user?.id && user.id === review.user_id;
            return (
              <article key={review.id} className="media-review-item stack-sm">
                <div className="section-header">
                  <div className="review-author-row">
                    {review.author?.id ? (
                      <Link to={`/users/${review.author.id}`} className="review-author-link">
                        <strong>
                          {review.author.display_name ||
                            (review.author.username ? `@${review.author.username}` : "CineMate Member")}
                        </strong>
                      </Link>
                    ) : (
                      <strong>CineMate Member</strong>
                    )}
                    <span className="muted">{formatDate(review.created_at)}</span>
                  </div>
                  <VerdictBadge verdict={review.verdict} verdictId={review.verdict_id} />
                </div>

                {review.title && <h3 className="review-headline">{review.title}</h3>}
                <p className="review-text">{review.body}</p>

                <div className="review-card-actions">
                  <button
                    type="button"
                    className={`review-action-btn ${review.liked_by_me ? "is-liked" : ""}`}
                    onClick={() => handleToggleLike(review)}
                    disabled={!isAuthenticated}
                  >
                    {review.liked_by_me ? "♥" : "♡"} {review.likes_count ?? 0}
                  </button>
                  <button
                    type="button"
                    className="review-action-btn"
                    onClick={() => setCommentsReview(review)}
                  >
                    💬 {review.comments_count ?? 0} Comments
                  </button>
                  {isOwn && (
                    <button
                      type="button"
                      className="review-action-btn review-menu-item-danger"
                      onClick={() => handleDelete(review)}
                    >
                      Delete
                    </button>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}

      <ReviewFormModal
        open={formOpen}
        mode={editingReview ? "edit" : "create"}
        mediaTitle={movieTitle}
        initialReview={editingReview}
        submitting={submitting}
        error={formError}
        onClose={() => {
          setFormOpen(false);
          setEditingReview(null);
        }}
        onSubmit={handleSaveReview}
      />

      <ReviewCommentsModal
        open={Boolean(commentsReview)}
        review={commentsReview}
        onClose={() => setCommentsReview(null)}
        onCommentsChanged={(revId, delta) => {
          setReviews((prev) =>
            prev.map((r) =>
              r.id === revId
                ? { ...r, comments_count: Math.max(0, (r.comments_count || 0) + delta) }
                : r
            )
          );
        }}
      />
    </section>
  );
}
