import { memo, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { fetchMediaSummary, getTmdbImageUrl } from "../api/movieApi";
import {
  getCachedMediaSummary,
  normalizeMediaType,
  seedMediaSummaries,
} from "../api/requestCache";

function hasDisplayMetadata(item) {
  return Boolean(item && (item.title || item.name));
}

function MovieCard({ movie, tmdbId, mediaType = "movie" }) {
  const resolvedId = movie?.id ?? tmdbId;
  const resolvedMediaType = normalizeMediaType(movie?.media_type || mediaType);

  const [resolvedMovie, setResolvedMovie] = useState(() => {
    if (hasDisplayMetadata(movie)) {
      seedMediaSummaries([movie], resolvedMediaType);
      return movie;
    }
    if (resolvedId) {
      return getCachedMediaSummary(resolvedMediaType, resolvedId);
    }
    return null;
  });

  useEffect(() => {
    if (hasDisplayMetadata(movie)) {
      seedMediaSummaries([movie], resolvedMediaType);
      setResolvedMovie(movie);
      return undefined;
    }
    if (!resolvedId) return undefined;

    const cached = getCachedMediaSummary(resolvedMediaType, resolvedId);
    if (cached) {
      setResolvedMovie(cached);
      return undefined;
    }

    const controller = new AbortController();
    fetchMediaSummary(
      resolvedId,
      { mediaType: resolvedMediaType },
      { signal: controller.signal }
    )
      .then((summary) => {
        if (!controller.signal.aborted && summary) {
          setResolvedMovie(summary);
        }
      })
      .catch(() => {
        // Keep card graceful fallback without infinite retries
      });

    return () => controller.abort();
  }, [movie, resolvedId, resolvedMediaType]);

  const item = resolvedMovie || movie || {};
  const posterUrl = getTmdbImageUrl(item.poster_path, "w342");
  const title = item.title || item.name || "Untitled";
  const rawDate = item.release_date || item.first_air_date || "";
  const releaseYear = rawDate ? rawDate.slice(0, 4) : "TBA";
  const detailPath =
    resolvedMediaType === "tv" ? `/tv/${resolvedId}` : `/movies/${resolvedId}`;

  return (
    <Link to={detailPath} className="movie-card">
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
      </div>
      <div className="movie-card-body">
        <h3 className="movie-card-title" title={title}>
          {title}
        </h3>
        <p className="movie-card-meta">{releaseYear}</p>
      </div>
    </Link>
  );
}

export default memo(MovieCard);
