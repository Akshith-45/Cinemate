import { memo, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { fetchMediaSummary, getTmdbImageUrl } from "../api/movieApi";
import {
  getCachedMediaSummary,
  normalizeMediaType,
  seedMediaSummaries,
} from "../api/requestCache";
import DatePill from "./DatePill";

const TODAY_ISO = new Date().toISOString().slice(0, 10);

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
  const isUpcoming = /^\d{4}-\d{2}-\d{2}$/.test(rawDate) && rawDate > TODAY_ISO;
  const cinemateCount = Number(item.cinemate_rating_count || 0);
  const rawCinemateAvg = item.cinemate_rating_avg ?? item.cinemate_average_rating;
  const voteAvg =
    cinemateCount > 0 && typeof rawCinemateAvg === "number" && rawCinemateAvg > 0
      ? rawCinemateAvg.toFixed(1)
      : null;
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
            width="342"
            height="513"
            loading="lazy"
            decoding="async"
          />
        ) : (
          <div className="movie-poster-fallback" aria-hidden="true">
            <span>No Poster</span>
          </div>
        )}
        {voteAvg && (
          <span className="movie-rating-pill" aria-label={`Rated ${voteAvg}`}>
            <span className="movie-rating-star" aria-hidden="true">&#9733;</span> {voteAvg}
          </span>
        )}
        {resolvedMediaType === "tv" && (
          <span className="movie-media-pill">TV</span>
        )}
        {isUpcoming && <span className="cm-status-pill--upcoming">Upcoming</span>}
      </div>
      <div className="movie-card-body">
        <h3 className="movie-card-title" title={title}>
          {title}
        </h3>
        <div className="cm-card-meta-row">
          <DatePill date={rawDate} fallback="TBA" />
          <div className="cm-card-meta-badges">
            <span className="cm-type-pill">{resolvedMediaType === "tv" ? "TV" : "Movie"}</span>
          </div>
        </div>
      </div>
    </Link>
  );
}

export default memo(MovieCard);
