import { useState } from "react";
import { Link } from "react-router-dom";
import { getTmdbImageUrl } from "../api/movieApi";
import VerdictBadge from "./VerdictBadge";

function formatReviewDate(isoDate) {
  if (!isoDate) return "";
  try {
    return new Date(isoDate).toLocaleDateString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
    });
  } catch {
    return "";
  }
}

export default function ReviewCard({
  review,
  isOwner = false,
  viewMode = "list",
  onEdit,
  onDelete,
  onToggleLike,
  onOpenComments,
  liking = false,
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [spoilerRevealed, setSpoilerRevealed] = useState(false);

  const snapshot = review.movie_snapshot || {};
  const mediaTitle = snapshot.title || `TMDB #${review.tmdb_id}`;
  const mediaYear = snapshot.release_year || "";
  const mediaLabel = review.media_type === "tv" ? "TV Show" : "Movie";
  const detailPath =
    review.media_type === "tv" ? `/tv/${review.tmdb_id}` : `/movies/${review.tmdb_id}`;
  const posterUrl = getTmdbImageUrl(snapshot.poster_path, "w185");
  const reviewDate = formatReviewDate(review.created_at);

  return (
    <article
      className={`review-card card ${viewMode === "grid" ? "review-card-grid" : "review-card-list"}`}
    >
      <Link to={detailPath} className="review-poster-link" aria-label={`Open ${mediaTitle}`}>
        {posterUrl ? (
          <img
            src={posterUrl}
            alt={mediaTitle}
            className="review-poster"
            loading="lazy"
          />
        ) : (
          <div className="review-poster-fallback" aria-hidden="true">
            {mediaLabel}
          </div>
        )}
      </Link>

      <div className="review-card-body">
        <div className="review-card-top">
          <div className="review-media-meta">
            <Link to={detailPath} className="review-media-title">
              {mediaTitle}
            </Link>
            <div className="review-submeta muted">
              <span className="badge badge-neutral">{mediaLabel}</span>
              {mediaYear && <span>{mediaYear}</span>}
              {reviewDate && (
                <>
                  <span>&middot;</span>
                  <span>Reviewed {reviewDate}</span>
                </>
              )}
            </div>
          </div>

          <div className="review-top-right">
            <VerdictBadge verdict={review.verdict} verdictId={review.verdict_id} />
            {isOwner && (
              <div className="review-menu-wrap">
                <button
                  type="button"
                  className="icon-button"
                  aria-label="Review actions"
                  aria-expanded={menuOpen}
                  onClick={() => setMenuOpen((prev) => !prev)}
                >
                  &#8942;
                </button>
                {menuOpen && (
                  <div className="review-menu-dropdown" role="menu">
                    <button
                      type="button"
                      role="menuitem"
                      className="review-menu-item"
                      onClick={() => {
                        setMenuOpen(false);
                        onEdit?.(review);
                      }}
                    >
                      Edit Review
                    </button>
                    <button
                      type="button"
                      role="menuitem"
                      className="review-menu-item review-menu-item-danger"
                      onClick={() => {
                        setMenuOpen(false);
                        onDelete?.(review);
                      }}
                    >
                      Delete Review
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>

        {review.title && <h3 className="review-headline">{review.title}</h3>}

        {review.contains_spoilers && !spoilerRevealed ? (
          <div className="spoiler-gate">
            <span className="muted">This review contains spoilers.</span>
            <button
              type="button"
              className="button button-secondary button-sm"
              onClick={() => setSpoilerRevealed(true)}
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
            onClick={() => onToggleLike?.(review)}
            disabled={liking}
            aria-pressed={Boolean(review.liked_by_me)}
          >
            <span aria-hidden="true">{review.liked_by_me ? "♥" : "♡"}</span>
            <span>{review.likes_count ?? 0}</span>
          </button>

          <button
            type="button"
            className="review-action-btn"
            onClick={() => onOpenComments?.(review)}
          >
            <span aria-hidden="true">💬</span>
            <span>{review.comments_count ?? 0} Comments</span>
          </button>
        </div>
      </div>
    </article>
  );
}
