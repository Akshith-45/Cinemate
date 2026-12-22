import { memo, useMemo } from "react";
import MovieCard from "./MovieCard";
import MovieGridSkeleton from "./MovieGridSkeleton";

function MovieSection({
  title,
  movies = [],
  loading = false,
  error = "",
  emptyMessage = "No movies found.",
  onRetry,
  headerAction = null,
  maxItems = 12,
  layout = "carousel",
}) {
  const visibleMovies = useMemo(() => {
    const seen = new Set();
    const deduped = [];
    for (const item of movies) {
      if (!item || item.id === undefined || item.id === null) continue;
      if (item.media_type === "person") continue;
      const key = `${item.media_type === "tv" ? "tv" : "movie"}:${item.id}`;
      if (seen.has(key)) continue;
      seen.add(key);
      deduped.push(item);
      if (maxItems && deduped.length >= maxItems) break;
    }
    return deduped;
  }, [movies, maxItems]);

  return (
    <section className="stack-sm movie-section">
      <div className="section-header">
        <h2>{title}</h2>
        {headerAction}
      </div>

      {loading && <MovieGridSkeleton count={6} />}

      {!loading && error && (
        <div className="alert alert-error section-error" role="alert">
          <span>{error}</span>
          {onRetry && (
            <button
              type="button"
              className="button button-secondary"
              onClick={onRetry}
            >
              Retry
            </button>
          )}
        </div>
      )}

      {!loading && !error && visibleMovies.length === 0 && (
        <div className="card empty-state">
          <p className="muted">{emptyMessage}</p>
        </div>
      )}

      {!loading && !error && visibleMovies.length > 0 && (
        <div className={layout === "grid" ? "movie-grid" : "movie-carousel"}>
          {visibleMovies.map((movie) => (
            <MovieCard
              key={`${movie.media_type === "tv" ? "tv" : "movie"}-${movie.id}`}
              movie={movie}
            />
          ))}
        </div>
      )}
    </section>
  );
}

export default memo(MovieSection);
