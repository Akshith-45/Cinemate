import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { fetchUserProfileActivity } from "../api/activityApi";
import MovieCard from "./MovieCard";
import MovieGridSkeleton from "./MovieGridSkeleton";

const CATEGORY_LABELS = {
  watched: "Watched",
  watchlist: "Watchlist",
  rewatched: "Rewatched",
  ratings: "Ratings",
};

function formatActivityDate(state, category) {
  const raw =
    category === "watchlist"
      ? state.watchlist_added_at || state.updated_at
      : category === "ratings"
        ? state.rated_at || state.updated_at
        : state.last_watched_at || state.updated_at;
  if (!raw) return "";
  try {
    return new Date(raw).toLocaleDateString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
    });
  } catch {
    return "";
  }
}

export default function ProfileActivitySection({
  userId,
  category = "watched",
  onCountsLoaded,
}) {
  const [mediaFilter, setMediaFilter] = useState("all");
  const [viewMode, setViewMode] = useState("grid");
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [page, setPage] = useState(1);

  const [items, setItems] = useState([]);
  const [pagination, setPagination] = useState({ page: 1, total: 0, total_pages: 0, has_next: false, has_prev: false });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [isPrivate, setIsPrivate] = useState(false);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
      setPage(1);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    setPage(1);
  }, [category, mediaFilter]);

  const loadActivity = useCallback(
    async (signal) => {
      if (!userId) {
        setLoading(false);
        return;
      }
      setLoading(true);
      setError("");
      setIsPrivate(false);
      try {
        const data = await fetchUserProfileActivity(
          userId,
          {
            category,
            mediaType: mediaFilter,
            search: debouncedSearch,
            page,
            limit: 12,
          },
          { signal }
        );
        if (signal?.aborted) return;
        setItems(data?.items || []);
        setPagination(
          data?.pagination || { page: 1, total: 0, total_pages: 0, has_next: false, has_prev: false }
        );
        if (onCountsLoaded && data?.counts) {
          onCountsLoaded(data.counts);
        }
      } catch (err) {
        if (err?.name === "AbortError" || err?.code === "REQUEST_ABORTED" || signal?.aborted) return;
        if (err?.status === 403) {
          setIsPrivate(true);
        } else {
          setError(err?.message || "Unable to load activity.");
        }
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [userId, category, mediaFilter, debouncedSearch, page, onCountsLoaded]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadActivity(controller.signal);
    return () => controller.abort();
  }, [loadActivity]);

  return (
    <section className="stack" data-testid={`profile-activity-${category}`}>
      <div className="review-toolbar card">
        <div className="review-filter-pills" role="tablist" aria-label="Filter activity by media">
          {[
            { value: "all", label: "All" },
            { value: "movie", label: "Movies" },
            { value: "tv", label: "TV Shows" },
          ].map((opt) => (
            <button
              key={opt.value}
              type="button"
              role="tab"
              aria-selected={mediaFilter === opt.value}
              className={`chip ${mediaFilter === opt.value ? "chip-active" : ""}`}
              onClick={() => setMediaFilter(opt.value)}
            >
              {opt.label}
            </button>
          ))}
        </div>

        <div className="review-toolbar-actions">
          <input
            type="search"
            className="review-search-input"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder={`Search ${CATEGORY_LABELS[category] || "activity"}...`}
            aria-label="Search activity titles"
          />
          <div className="toggle-group" role="group" aria-label="View mode">
            <button
              type="button"
              className={`chip ${viewMode === "grid" ? "chip-active" : ""}`}
              onClick={() => setViewMode("grid")}
            >
              Grid
            </button>
            <button
              type="button"
              className={`chip ${viewMode === "list" ? "chip-active" : ""}`}
              onClick={() => setViewMode("list")}
            >
              List
            </button>
          </div>
        </div>
      </div>

      {loading && <MovieGridSkeleton count={6} />}

      {!loading && isPrivate && (
        <div className="card profile-empty-state">
          <p className="muted">This user's {CATEGORY_LABELS[category]?.toLowerCase() || "activity"} is private.</p>
        </div>
      )}

      {!loading && !isPrivate && error && (
        <div className="alert alert-error section-error" role="alert">
          <span>{error}</span>
          <button
            type="button"
            className="button button-secondary"
            onClick={() => loadActivity()}
          >
            Retry
          </button>
        </div>
      )}

      {!loading && !isPrivate && !error && items.length === 0 && (
        <div className="card profile-empty-state">
          <p className="muted">No titles in {CATEGORY_LABELS[category] || category} yet.</p>
        </div>
      )}

      {!loading && !isPrivate && !error && items.length > 0 && (
        <>
          {viewMode === "grid" ? (
            <div className="movie-grid">
              {items.map((st) => {
                const snap = st.movie_snapshot || {};
                const cardMovie = {
                  id: st.tmdb_id,
                  media_type: st.media_type,
                  title: snap.title || "",
                  poster_path: snap.poster_path || null,
                  release_date: snap.release_year ? `${snap.release_year}-01-01` : "",
                };
                return (
                  <div key={`${st.media_type}:${st.tmdb_id}`} className="stack-xs">
                    <MovieCard
                      movie={cardMovie}
                      tmdbId={st.tmdb_id}
                      mediaType={st.media_type}
                    />
                    <div className="activity-card-meta">
                      {st.watch_count > 1 && (
                        <span className="badge badge-neutral">{st.watch_count}x watched</span>
                      )}
                      {typeof st.rating === "number" && (
                        <span className="badge badge-neutral">Rated {st.rating}/10</span>
                      )}
                      {formatActivityDate(st, category) && (
                        <span className="muted">{formatActivityDate(st, category)}</span>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="stack-sm">
              {items.map((st) => {
                const snap = st.movie_snapshot || {};
                const title = snap.title || `Title #${st.tmdb_id}`;
                const detailPath = st.media_type === "tv" ? `/tv/${st.tmdb_id}` : `/movies/${st.tmdb_id}`;
                return (
                  <Link
                    key={`${st.media_type}:${st.tmdb_id}`}
                    to={detailPath}
                    className="card activity-list-row"
                  >
                    <div>
                      <strong>{title}</strong>
                      <span className="muted">
                        {" "}
                        &middot; {st.media_type === "tv" ? "TV" : "Movie"}
                        {snap.release_year ? ` (${snap.release_year})` : ""}
                      </span>
                    </div>
                    <div className="activity-card-meta">
                      {st.watched && <span className="badge badge-neutral">Watched ({st.watch_count || 1}x)</span>}
                      {st.in_watchlist && <span className="badge badge-neutral">Watchlist</span>}
                      {typeof st.rating === "number" && (
                        <span className="badge badge-neutral">{st.rating}/10</span>
                      )}
                      {formatActivityDate(st, category) && (
                        <span className="muted">{formatActivityDate(st, category)}</span>
                      )}
                    </div>
                  </Link>
                );
              })}
            </div>
          )}

          {pagination.total_pages > 1 && (
            <div className="pagination">
              <button
                type="button"
                className="button button-secondary"
                disabled={!pagination.has_prev}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                Previous
              </button>
              <span className="muted">
                Page {pagination.page} of {pagination.total_pages}
              </span>
              <button
                type="button"
                className="button button-secondary"
                disabled={!pagination.has_next}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
