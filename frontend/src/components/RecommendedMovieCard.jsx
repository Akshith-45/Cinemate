import { memo } from "react";
import { Link } from "react-router-dom";
import { getTmdbImageUrl } from "../api/movieApi";

function RecommendedMovieCard({ item, onFeedback, busyKey = "" }) {
  const resolvedId = item?.tmdb_id;
  const resolvedMediaType = item?.media_type === "tv" ? "tv" : "movie";
  const itemKey = `${resolvedMediaType}:${resolvedId}`;
  const posterUrl = getTmdbImageUrl(item?.poster_path, "w342");
  const title = item?.title || "Untitled";
  const releaseYear = item?.release_year || (item?.release_date ? String(item.release_date).slice(0, 4) : "TBA");
  const detailPath = resolvedMediaType === "tv" ? `/tv/${resolvedId}` : `/movies/${resolvedId}`;
  const isBusy = busyKey === itemKey;
  const activeFeedback = item?.user_feedback || "";

  return (
    <article className="movie-card rec-card" data-testid={`rec-card-${resolvedMediaType}-${resolvedId}`}>
      <Link to={detailPath} className="rec-card-link">
        <div className="movie-poster-wrap">
          {posterUrl ? (
            <img
              src={posterUrl}
              alt={title}
              className="movie-poster"
              loading="lazy"
            />
          ) : (
            <div className="movie-poster-fallback" aria-hidden="true">
              <span>No Poster</span>
            </div>
          )}
          {item?.is_hidden_gem && (
            <span className="rec-badge rec-badge-gem">Hidden Gem</span>
          )}
        </div>
        <div className="movie-card-body">
          <h3 className="movie-card-title" title={title}>
            {title}
          </h3>
          <p className="movie-card-meta">
            <span>{releaseYear}</span>
            <span> &middot; {resolvedMediaType === "tv" ? "TV" : "Movie"}</span>
          </p>
        </div>
      </Link>

      {item?.explanation && (
        <p className="rec-explanation" title={item.explanation}>
          {item.explanation}
        </p>
      )}

      {onFeedback && (
        <div className="rec-feedback-row" role="group" aria-label={`Feedback for ${title}`}>
          <button
            type="button"
            className={`rec-fb-btn ${activeFeedback === "liked" ? "rec-fb-btn-active" : ""}`}
            disabled={isBusy}
            onClick={() => onFeedback(item, "liked")}
            aria-label={`Like ${title}`}
          >
            Like
          </button>
          <button
            type="button"
            className="rec-fb-btn"
            disabled={isBusy}
            onClick={() => onFeedback(item, "not_interested")}
            aria-label={`Not interested in ${title}`}
          >
            Hide
          </button>
        </div>
      )}
    </article>
  );
}

export default memo(RecommendedMovieCard);
