import { memo } from "react";
import { Link } from "react-router-dom";
import { getTmdbImageUrl } from "../api/movieApi";
import DatePill from "./DatePill";

function RecommendedMovieCard({ item }) {
  const resolvedId = item?.tmdb_id;
  const resolvedMediaType = item?.media_type === "tv" ? "tv" : "movie";
  const posterUrl = getTmdbImageUrl(item?.poster_path, "w342");
  const title = item?.title || "Untitled";
  const rawDate = item?.release_date || item?.first_air_date || "";
  const dateFallback = item?.release_year ? String(item.release_year) : "TBA";
  const detailPath = resolvedMediaType === "tv" ? `/tv/${resolvedId}` : `/movies/${resolvedId}`;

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
          <div className="cm-card-meta-row">
            <DatePill date={rawDate} fallback={dateFallback} />
            <div className="cm-card-meta-badges">
              <span className="cm-type-pill">{resolvedMediaType === "tv" ? "TV" : "Movie"}</span>
            </div>
          </div>
        </div>
      </Link>

      {item?.explanation && (
        <p className="rec-explanation" title={item.explanation}>
          {item.explanation}
        </p>
      )}
    </article>
  );
}

export default memo(RecommendedMovieCard);
