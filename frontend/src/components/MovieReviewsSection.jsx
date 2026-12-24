import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  createReview,
  deleteReview,
  fetchMediaReviews,
  likeReview,
  removeMediaVerdict,
  submitMediaVerdict,
  unlikeReview,
  updateReview,
} from "../api/reviewApi";
import { useAuth } from "../context/AuthContext";
import { useOptionalToast } from "../context/ToastContext";
import CommunityVerdictChart from "./CommunityVerdictChart";
import InlineReviewForm from "./InlineReviewForm";
import ReviewCommentsModal from "./ReviewCommentsModal";
import VerdictBadge from "./VerdictBadge";
import { formatNumericDate } from "../utils/dateFormat";

const INITIAL_REVIEWS_LIMIT = 3;
const LOAD_MORE_REVIEWS_STEP = 6;

function formatDate(iso) {
  return formatNumericDate(iso, "");
}

function getAuthorDisplayName(author) {
  if (!author) return "RAID Member";
  return author.display_name || (author.username ? `@${author.username}` : "RAID Member");
}

function getAuthorInitials(author) {
  const raw = String(author?.display_name || author?.username || "R").trim();
  const parts = raw.replace(/^@/, "").split(/\s+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }
  return (parts[0]?.slice(0, 2) || "R").toUpperCase();
}

function ReviewAuthorAvatar({ author }) {
  const [imgError, setImgError] = useState(false);
  const avatarUrl = String(author?.profile_picture_url || "").trim();
  const displayName = getAuthorDisplayName(author);

  if (avatarUrl && !imgError) {
    return (
      <img
        key={avatarUrl}
        src={avatarUrl}
        alt={`${displayName} avatar`}
        className="review-author-avatar"
        loading="lazy"
        onError={() => setImgError(true)}
      />
    );
  }

  return (
    <span
      className="review-author-avatar review-author-avatar-fallback"
      aria-hidden="true"
      data-testid="review-author-avatar-fallback"
    >
      {getAuthorInitials(author)}
    </span>
  );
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
  const { toastSuccess, toastError } = useOptionalToast();
  const sectionRef = useRef(null);
  const writeButtonRef = useRef(null);

  const [reviews, setReviews] = useState([]);
  const [totalCount, setTotalCount] = useState(0);
  const [myServerReview, setMyServerReview] = useState(null);
  const [verdictSummary, setVerdictSummary] = useState(null);
  const [verdictBusy, setVerdictBusy] = useState(false);
  const [revealedSpoilers, setRevealedSpoilers] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadMoreError, setLoadMoreError] = useState("");

  const [formOpen, setFormOpen] = useState(false);
  const [editingReview, setEditingReview] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState("");
  const [commentsReview, setCommentsReview] = useState(null);

  const loadReviews = useCallback(async ({ forceRefresh = false } = {}) => {
    setLoading(true);
    setError("");
    setLoadMoreError("");
    try {
      const res = await fetchMediaReviews(
        tmdbId,
        { media_type: mediaType, skip: 0, limit: INITIAL_REVIEWS_LIMIT },
        { forceRefresh }
      );
      setReviews(res?.data?.items || []);
      setTotalCount(res?.data?.total_count || 0);
      setMyServerReview(res?.data?.my_review || null);
      if (res?.data?.verdict_summary) {
        setVerdictSummary(res.data.verdict_summary);
      }
    } catch (err) {
      setError(err.message || "Unable to load reviews.");
    } finally {
      setLoading(false);
    }
  }, [tmdbId, mediaType]);

  const handleLoadMoreReviews = useCallback(async () => {
    if (loadingMore || loading) return;
    setLoadingMore(true);
    setLoadMoreError("");
    try {
      const res = await fetchMediaReviews(
        tmdbId,
        { media_type: mediaType, skip: reviews.length, limit: LOAD_MORE_REVIEWS_STEP },
        { forceRefresh: true }
      );
      const nextItems = res?.data?.items || [];
      setReviews((prev) => {
        const seen = new Set(prev.map((item) => item.id));
        const uniqueNext = nextItems.filter((item) => item?.id && !seen.has(item.id));
        return [...prev, ...uniqueNext];
      });
      if (typeof res?.data?.total_count === "number") {
        setTotalCount(res.data.total_count);
      }
    } catch (err) {
      setLoadMoreError(err.message || "Unable to load more reviews.");
    } finally {
      setLoadingMore(false);
    }
  }, [loadingMore, loading, tmdbId, mediaType, reviews.length]);

  useEffect(() => {
    loadReviews();
  }, [loadReviews]);

  useEffect(() => {
    if (!initialCommentsReviewId || loading) return;
    const target = reviews.find((review) => review.id === initialCommentsReviewId);
    if (target) setCommentsReview(target);
  }, [initialCommentsReviewId, loading, reviews]);

  const myActiveReview =
    myServerReview || (user?.id ? reviews.find((r) => r.user_id === user.id) : null);

  function openInlineForm(targetReview = null) {
    setEditingReview(targetReview);
    setFormError("");
    setFormOpen(true);
    if (typeof sectionRef.current?.scrollIntoView === "function") {
      sectionRef.current.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  function closeInlineForm({ restoreFocus = true } = {}) {
    setFormOpen(false);
    setEditingReview(null);
    setFormError("");
    if (restoreFocus) {
      window.setTimeout(() => {
        writeButtonRef.current?.focus({ preventScroll: true });
      }, 0);
    }
  }

  async function handleSaveReview(payload) {
    if (submitting) return;
    setSubmitting(true);
    setFormError("");
    try {
      const isEditing = Boolean(editingReview);
      if (isEditing) {
        await updateReview(editingReview.id, payload);
      } else {
        await createReview(tmdbId, { ...payload, media_type: mediaType });
      }
      setFormOpen(false);
      setEditingReview(null);
      toastSuccess(isEditing ? "Review updated!" : "Review published!");
      await loadReviews({ forceRefresh: true });
    } catch (err) {
      const msg = err?.message || "Unable to save review.";
      if (err?.status === 409 || /already reviewed/i.test(msg)) {
        await loadReviews({ forceRefresh: true });
        const conflictMsg = "You already have an active review for this title. Edit your existing review instead.";
        setFormError(conflictMsg);
        toastError(conflictMsg);
      } else {
        setFormError(msg);
        toastError(msg);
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

  async function handleVerdictVote(verdictId, alreadySelected) {
    if (!isAuthenticated || isUpcoming || verdictBusy) return;
    setVerdictBusy(true);
    try {
      const res = alreadySelected
        ? await removeMediaVerdict(tmdbId, { media_type: mediaType })
        : await submitMediaVerdict(tmdbId, { media_type: mediaType, verdict_id: verdictId });
      if (res?.data?.verdict_summary) {
        setVerdictSummary(res.data.verdict_summary);
      }
      toastSuccess(alreadySelected ? "Verdict removed." : "Verdict saved.");
    } catch (err) {
      toastError(err?.message || "Unable to update verdict.");
    } finally {
      setVerdictBusy(false);
    }
  }

  return (
    <section
      ref={sectionRef}
      className="card stack cm-reviews-combined-section"
      aria-label="Community Verdict and User Reviews"
    >
      <CommunityVerdictChart
        summary={verdictSummary}
        isAuthenticated={isAuthenticated}
        isUpcoming={isUpcoming}
        busy={verdictBusy}
        onVote={handleVerdictVote}
      />

      <hr className="cm-verdict-divider" />

      <div className="section-header">
        <div>
          <h2>Reviews ({totalCount})</h2>
        </div>
        {isAuthenticated ? (
          myActiveReview ? (
            <button
              ref={writeButtonRef}
              type="button"
              className="button button-secondary"
              onClick={() => openInlineForm(myActiveReview)}
            >
              Edit Your Review
            </button>
          ) : isUpcoming ? (
            <span className="muted" style={{ fontSize: "0.85rem" }}>
              Reviews unlock after release{releaseDateLabel ? ` (${releaseDateLabel})` : ""}.
            </span>
          ) : (
            <button
              ref={writeButtonRef}
              type="button"
              className="button"
              onClick={() => openInlineForm(null)}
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

      <InlineReviewForm
        open={formOpen}
        mode={editingReview ? "edit" : "create"}
        mediaTitle={movieTitle}
        initialReview={editingReview}
        submitting={submitting}
        error={formError}
        onCancel={() => closeInlineForm({ restoreFocus: true })}
        onSubmit={handleSaveReview}
      />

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
            const authorName = getAuthorDisplayName(review.author);
            const authorProfilePath = review.author?.id ? `/users/${review.author.id}` : null;
            return (
              <article key={review.id} className="media-review-item stack-sm">
                <div className="review-card-header">
                  <div className="review-author-row">
                    {authorProfilePath ? (
                      <Link
                        to={authorProfilePath}
                        className="review-author-avatar-link"
                        aria-label={`View ${authorName}'s profile`}
                      >
                        <ReviewAuthorAvatar author={review.author} />
                      </Link>
                    ) : (
                      <ReviewAuthorAvatar author={review.author} />
                    )}
                    <div className="review-author-meta">
                      {authorProfilePath ? (
                        <Link to={authorProfilePath} className="review-author-link">
                          <strong>{authorName}</strong>
                        </Link>
                      ) : (
                        <strong>{authorName}</strong>
                      )}
                      <span className="muted review-author-date">{formatDate(review.created_at)}</span>
                    </div>
                  </div>
                  <VerdictBadge verdict={review.verdict} verdictId={review.verdict_id} />
                </div>

                {review.title && <h3 className="review-headline">{review.title}</h3>}
                {review.contains_spoilers && !revealedSpoilers[review.id] ? (
                  <div className="review-spoiler-box">
                    <span>This review contains spoilers.</span>
                    <button
                      type="button"
                      className="button button-secondary button-sm"
                      onClick={() =>
                        setRevealedSpoilers((prev) => ({ ...prev, [review.id]: true }))
                      }
                    >
                      Reveal Spoiler
                    </button>
                  </div>
                ) : (
                  <p className="review-text">{review.body}</p>
                )}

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

          {loadMoreError && (
            <div className="alert alert-error" role="alert">
              <span>{loadMoreError}</span>
              <button
                type="button"
                className="button button-secondary button-sm"
                onClick={handleLoadMoreReviews}
                style={{ marginLeft: "0.65rem" }}
              >
                Retry
              </button>
            </div>
          )}

          {reviews.length < totalCount ? (
            <div className="cm-view-more-reviews-wrap">
              <button
                type="button"
                className="button button-secondary cm-view-more-reviews-btn"
                onClick={handleLoadMoreReviews}
                disabled={loadingMore}
                data-testid="view-more-reviews-btn"
              >
                {loadingMore ? "Loading more reviews..." : "↓ View More Reviews"}
              </button>
            </div>
          ) : (
            totalCount > INITIAL_REVIEWS_LIMIT && (
              <p className="muted cm-all-reviews-shown" data-testid="all-reviews-shown">
                All {totalCount} reviews shown
              </p>
            )
          )}
        </div>
      )}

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
