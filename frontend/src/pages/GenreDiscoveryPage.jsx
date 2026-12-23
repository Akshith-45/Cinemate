import { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import {
  discoverMovies,
  discoverTv,
  fetchMovieGenres,
  fetchTvGenres,
} from "../api/movieApi";
import MovieCard from "../components/MovieCard";
import MovieGridSkeleton from "../components/MovieGridSkeleton";

export default function GenreDiscoveryPage() {
  const { genreId: routeGenreId } = useParams();
  const [mediaType, setMediaType] = useState("movie");
  const [genres, setGenres] = useState([]);
  const [selectedGenreId, setSelectedGenreId] = useState(routeGenreId ? String(routeGenreId) : "");
  const [sortBy, setSortBy] = useState("popularity.desc");

  const [items, setItems] = useState([]);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [genresLoading, setGenresLoading] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    setGenresLoading(true);
    const fn = mediaType === "tv" ? fetchTvGenres : fetchMovieGenres;
    fn({}, { signal: controller.signal })
      .then((res) => {
        if (!controller.signal.aborted) {
          const list = res?.data?.genres || res?.genres || [];
          setGenres(list);
          if (!selectedGenreId && list.length > 0) {
            setSelectedGenreId(String(list[0].id));
          } else if (list.length === 0) {
            setLoading(false);
          }
          setGenresLoading(false);
        }
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          setGenres([]);
          setError(err?.message || "Unable to load genres.");
          setGenresLoading(false);
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [mediaType]);

  const loadTitles = useCallback(
    async (pageNum = 1, signal) => {
      if (!selectedGenreId) {
        setItems([]);
        if (!genresLoading) setLoading(false);
        return;
      }
      if (pageNum === 1) {
        setItems([]);
      }
      setLoading(true);
      setError("");
      try {
        const fn = mediaType === "tv" ? discoverTv : discoverMovies;
        const res = await fn(
          { page: pageNum, genre_ids: selectedGenreId, sort_by: sortBy },
          { signal }
        );
        if (signal?.aborted) return;
        const payload = res?.data || res || {};
        setItems((prev) => (pageNum === 1 ? payload.results || [] : [...prev, ...(payload.results || [])]));
        setPage(Number(payload.page || pageNum));
        setTotalPages(Number(payload.total_pages || 1));
      } catch (err) {
        if (err?.name !== "AbortError" && !signal?.aborted) {
          setError(err?.message || "Unable to load genre titles.");
        }
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [mediaType, selectedGenreId, sortBy, genresLoading]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadTitles(1, controller.signal);
    return () => controller.abort();
  }, [loadTitles]);

  const activeGenreName =
    genres.find((g) => String(g.id) === String(selectedGenreId))?.name || "Selected Genre";

  return (
    <div className="stack-lg">
      <div className="page-header">
        <div>
          <h1>Explore by Genre</h1>
          <p className="muted">
            Browse popular and top-rated {mediaType === "tv" ? "TV shows" : "movies"} across TMDB genres.
          </p>
        </div>

        <div className="row-actions">
          <div className="pill-row" role="group" aria-label="Media type">
            <button
              type="button"
              className={`pill ${mediaType === "movie" ? "pill-active" : ""}`}
              onClick={() => {
                setMediaType("movie");
                setSelectedGenreId("");
              }}
            >
              Movies
            </button>
            <button
              type="button"
              className={`pill ${mediaType === "tv" ? "pill-active" : ""}`}
              onClick={() => {
                setMediaType("tv");
                setSelectedGenreId("");
              }}
            >
              TV Shows
            </button>
          </div>

          <select
            aria-label="Sort genre titles"
            value={sortBy}
            onChange={(e) => {
              setSortBy(e.target.value);
              setPage(1);
            }}
          >
            <option value="popularity.desc">Most Popular</option>
            <option value="vote_average.desc">Top Rated</option>
            <option value="primary_release_date.desc">Newest Releases</option>
          </select>
        </div>
      </div>

      {genres.length > 0 && (
        <div className="pill-row" role="group" aria-label="Genres">
          {genres.map((g) => (
            <button
              key={g.id}
              type="button"
              className={`pill ${String(selectedGenreId) === String(g.id) ? "pill-active" : ""}`}
              onClick={() => {
                setSelectedGenreId(String(g.id));
                setPage(1);
              }}
            >
              {g.name}
            </button>
          ))}
        </div>
      )}

      {error && (
        <div className="alert alert-error section-error" role="alert">
          <span>{error}</span>
          <button type="button" className="button button-secondary" onClick={() => loadTitles(1)}>
            Retry
          </button>
        </div>
      )}

      <section className="stack-sm">
        <h2 style={{ margin: 0 }}>{activeGenreName}</h2>
        {(loading || genresLoading) && items.length === 0 ? (
          <MovieGridSkeleton count={12} />
        ) : items.length === 0 ? (
          <div className="card empty-state">
            <p className="muted">No titles found for this genre.</p>
          </div>
        ) : (
          <div className="movie-grid">
            {items.map((item) => (
              <MovieCard key={`${mediaType}:${item.id}`} movie={item} mediaType={mediaType} />
            ))}
          </div>
        )}
      </section>

      {page < totalPages && (
        <div className="row-actions">
          <button
            type="button"
            className="button button-secondary"
            disabled={loading}
            onClick={() => loadTitles(page + 1)}
          >
            {loading ? "Loading..." : "Load More"}
          </button>
        </div>
      )}
    </div>
  );
}
