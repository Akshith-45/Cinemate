import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useOptionalAuth } from "../context/AuthContext";
import {
  discoverMovies,
  fetchCuratedCatalog,
  fetchMovieGenres,
  fetchNowPlayingMovies,
  fetchPopularMovies,
  fetchTheatricalSpotlight,
  fetchTrending,
  fetchUpcomingMovies,
  getTmdbImageUrl,
  searchIntelligentMovies,
} from "../api/movieApi";
import MovieSection from "../components/MovieSection";
import PersonalisedForYou from "../components/PersonalisedForYou";
import { formatLongDate } from "../utils/dateFormat";

const SORT_OPTIONS = [
  { value: "popularity.desc", label: "Most Popular" },
  { value: "vote_average.desc", label: "Top Rated" },
  { value: "primary_release_date.desc", label: "Newest Releases" },
  { value: "revenue.desc", label: "Highest Grossing" },
  { value: "title.asc", label: "Title (A–Z)" },
];

const INITIAL_LIST_STATE = { loading: true, items: [], error: "", page: 1, totalPages: 1 };

export default function DiscoverPage() {
  const { isAuthenticated } = useOptionalAuth();
  const [searchInput, setSearchInput] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");

  const [selectedGenre, setSelectedGenre] = useState("");
  const [yearInput, setYearInput] = useState("");
  const [debouncedYear, setDebouncedYear] = useState("");
  const [minRating, setMinRating] = useState("");
  const [sortBy, setSortBy] = useState("popularity.desc");
  const [trendingWindow, setTrendingWindow] = useState("day");

  const [genres, setGenres] = useState([]);
  const [genresError, setGenresError] = useState("");

  const [curated, setCurated] = useState({ editor_picks: [], talk_of_the_town: [] });
  const [theatricalSpotlight, setTheatricalSpotlight] = useState({
    loading: true,
    candidates: [],
    spotlight: null,
  });
  const [spotlightOffset, setSpotlightOffset] = useState(0);
  const [trending, setTrending] = useState(INITIAL_LIST_STATE);
  const [popular, setPopular] = useState(INITIAL_LIST_STATE);
  const [nowPlaying, setNowPlaying] = useState(INITIAL_LIST_STATE);
  const [upcoming, setUpcoming] = useState(INITIAL_LIST_STATE);

  const [searchState, setSearchState] = useState({
    ...INITIAL_LIST_STATE,
    loading: false,
    intent: null,
    franchiseContext: null,
    relatedContinuations: [],
  });
  const [searchPage, setSearchPage] = useState(1);

  const [discoverState, setDiscoverState] = useState({ ...INITIAL_LIST_STATE, loading: false });
  const [discoverPage, setDiscoverPage] = useState(1);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQuery(searchInput.trim());
      setSearchPage(1);
    }, 350);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      const trimmed = yearInput.trim();
      setDebouncedYear(trimmed);
    }, 350);
    return () => window.clearTimeout(timer);
  }, [yearInput]);

  useEffect(() => {
    const controller = new AbortController();
    fetchMovieGenres({}, { signal: controller.signal })
      .then((res) => {
        if (!controller.signal.aborted) {
          setGenres(res.data?.genres || []);
        }
      })
      .catch((err) => {
        if (!controller.signal.aborted && err.code !== "REQUEST_ABORTED") {
          setGenresError(err.message || "Unable to load genres.");
        }
      });
    return () => {
      controller.abort();
    };
  }, []);

  const loadTrending = useCallback(
    async ({ forceRefresh = false } = {}) => {
      setTrending((prev) => ({ ...prev, loading: true, error: "" }));
      try {
        const res = await fetchTrending(
          { media_type: "movie", time_window: trendingWindow, page: 1 },
          { forceRefresh }
        );
        setTrending({
          loading: false,
          items: res.data?.results || [],
          error: "",
          page: res.data?.page || 1,
          totalPages: res.data?.total_pages || 1,
        });
      } catch (err) {
        if (err.code === "REQUEST_ABORTED") return;
        setTrending((prev) => ({
          ...prev,
          loading: false,
          error: err.message || "Failed to load trending movies.",
        }));
      }
    },
    [trendingWindow]
  );

  const loadStaticSection = useCallback(
    async (fetcher, setter, fallbackMsg, { forceRefresh = false } = {}) => {
      setter((prev) => ({ ...prev, loading: true, error: "" }));
      try {
        const res = await fetcher({ page: 1 }, { forceRefresh });
        setter({
          loading: false,
          items: res.data?.results || [],
          error: "",
          page: res.data?.page || 1,
          totalPages: res.data?.total_pages || 1,
        });
      } catch (err) {
        if (err.code === "REQUEST_ABORTED") return;
        setter((prev) => ({
          ...prev,
          loading: false,
          error: err.message || fallbackMsg,
        }));
      }
    },
    []
  );

  useEffect(() => {
    loadTrending();
  }, [loadTrending]);

  useEffect(() => {
    loadStaticSection(fetchPopularMovies, setPopular, "Failed to load popular movies.");
    loadStaticSection(fetchNowPlayingMovies, setNowPlaying, "Failed to load now playing movies.");
    loadStaticSection(fetchUpcomingMovies, setUpcoming, "Failed to load upcoming movies.");
    fetchCuratedCatalog()
      .then((res) => {
        const d = res?.data || {};
        setCurated({
          editor_picks: d.editor_picks || [],
          talk_of_the_town: d.talk_of_the_town || [],
        });
      })
      .catch(() => {});
  }, [loadStaticSection]);

  const validDebouncedYear =
    /^\d{4}$/.test(debouncedYear) && Number(debouncedYear) >= 1888 ? debouncedYear : "";

  const hasActiveFilters = Boolean(
    selectedGenre || validDebouncedYear || minRating || sortBy !== "popularity.desc"
  );

  useEffect(() => {
    if (!debouncedQuery) {
      setSearchState({ ...INITIAL_LIST_STATE, loading: false });
      return undefined;
    }

    const controller = new AbortController();
    setSearchState((prev) => ({ ...prev, loading: true, error: "" }));

    searchIntelligentMovies(
      {
        query: debouncedQuery,
        page: searchPage,
        year: validDebouncedYear || undefined,
      },
      { signal: controller.signal }
    )
      .then((res) => {
        if (controller.signal.aborted) return;
        setSearchState({
          loading: false,
          items: res.data?.results || [],
          error: "",
          page: res.data?.page || 1,
          totalPages: Math.min(res.data?.total_pages || 1, 500),
          intent: res.data?.intent || null,
          franchiseContext: res.data?.franchise_context || null,
          relatedContinuations: res.data?.related_continuations || [],
        });
      })
      .catch((err) => {
        if (controller.signal.aborted || err.code === "REQUEST_ABORTED") return;
        setSearchState((prev) => ({
          ...prev,
          loading: false,
          error: err.errors?.year || err.errors?.query || err.message || "Search failed.",
        }));
      });

    return () => controller.abort();
  }, [debouncedQuery, searchPage, validDebouncedYear]);

  useEffect(() => {
    if (debouncedQuery || !hasActiveFilters) {
      setDiscoverState({ ...INITIAL_LIST_STATE, loading: false });
      return undefined;
    }

    const controller = new AbortController();
    setDiscoverState((prev) => ({ ...prev, loading: true, error: "" }));

    discoverMovies(
      {
        page: discoverPage,
        sort_by: sortBy,
        year: validDebouncedYear || undefined,
        genre_ids: selectedGenre || undefined,
        vote_average_gte: minRating || undefined,
      },
      { signal: controller.signal }
    )
      .then((res) => {
        if (controller.signal.aborted) return;
        setDiscoverState({
          loading: false,
          items: res.data?.results || [],
          error: "",
          page: res.data?.page || 1,
          totalPages: Math.min(res.data?.total_pages || 1, 500),
        });
      })
      .catch((err) => {
        if (controller.signal.aborted || err.code === "REQUEST_ABORTED") return;
        setDiscoverState((prev) => ({
          ...prev,
          loading: false,
          error:
            err.errors?.year ||
            err.errors?.genre_ids ||
            err.errors?.sort_by ||
            err.message ||
            "Failed to filter movies.",
        }));
      });

    return () => controller.abort();
  }, [debouncedQuery, hasActiveFilters, discoverPage, sortBy, validDebouncedYear, selectedGenre, minRating]);

  function handleResetFilters() {
    setSearchInput("");
    setDebouncedQuery("");
    setSelectedGenre("");
    setYearInput("");
    setDebouncedYear("");
    setMinRating("");
    setSortBy("popularity.desc");
    setSearchPage(1);
    setDiscoverPage(1);
  }

  function handleGenreChipClick(genreId) {
    setSelectedGenre((prev) => (prev === String(genreId) ? "" : String(genreId)));
    setDiscoverPage(1);
  }

  const loadTheatricalSpotlight = useCallback(async (signal) => {
    setTheatricalSpotlight((prev) => ({ ...prev, loading: true }));
    try {
      const res = await fetchTheatricalSpotlight({ region: "IN" }, { signal });
      if (signal?.aborted) return;
      const payload = res?.data || {};
      setTheatricalSpotlight({
        loading: false,
        candidates: Array.isArray(payload.candidates) ? payload.candidates : [],
        spotlight: payload.spotlight || null,
      });
    } catch {
      if (!signal?.aborted) {
        setTheatricalSpotlight({ loading: false, candidates: [], spotlight: null });
      }
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    loadTheatricalSpotlight(controller.signal);
    return () => controller.abort();
  }, [loadTheatricalSpotlight]);

  const activeGenreName = genres.find((g) => String(g.id) === selectedGenre)?.name;
  const spotlightCandidates = theatricalSpotlight.candidates;
  const defaultSpotlightIdx = useMemo(() => {
    if (!spotlightCandidates.length || !theatricalSpotlight.spotlight) return 0;
    const found = spotlightCandidates.findIndex(
      (c) => c.id === theatricalSpotlight.spotlight.id
    );
    return found >= 0 ? found : 0;
  }, [spotlightCandidates, theatricalSpotlight.spotlight]);
  const spotlightIndex =
    spotlightCandidates.length > 0
      ? (defaultSpotlightIdx + spotlightOffset) % spotlightCandidates.length
      : 0;
  const spotlightMovie =
    !debouncedQuery && !hasActiveFilters
      ? spotlightCandidates[spotlightIndex] || null
      : null;
  const spotlightBackdrop = spotlightMovie?.backdrop_path
    ? getTmdbImageUrl(spotlightMovie.backdrop_path, "w1280")
    : null;
  const spotlightReleaseDate = formatLongDate(spotlightMovie?.release_date, "");

  return (
    <div className="stack-lg">
      {!debouncedQuery && !hasActiveFilters && theatricalSpotlight.loading && (
        <section className="hero-spotlight card skeleton-hero" aria-busy="true" aria-label="Loading Theatrical Spotlight">
          <div className="skeleton-pill" />
          <div className="skeleton-line skeleton-line-lg" />
          <div className="skeleton-line" />
        </section>
      )}

      {!debouncedQuery && !hasActiveFilters && !theatricalSpotlight.loading && spotlightMovie && (
        <section className="hero-spotlight card" aria-label="Featured Spotlight">
          {spotlightBackdrop && (
            <div
              className="hero-spotlight-backdrop"
              style={{ backgroundImage: `url(${spotlightBackdrop})` }}
              aria-hidden="true"
            />
          )}
          <div className="hero-spotlight-content stack-sm">
            <div className="hero-spotlight-meta">
              <span className="cm-now-showing-pill">NOW SHOWING</span>
              <span className="badge">Trending Spotlight</span>
              {spotlightReleaseDate && (
                <span className="cm-date-pill cm-date-pill--spotlight">
                  <svg
                    className="cm-date-pill-icon"
                    width="12"
                    height="12"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                  >
                    <rect x="3" y="4" width="18" height="18" rx="2" ry="2" />
                    <line x1="16" y1="2" x2="16" y2="6" />
                    <line x1="8" y1="2" x2="8" y2="6" />
                    <line x1="3" y1="10" x2="21" y2="10" />
                  </svg>
                  <span>{spotlightReleaseDate}</span>
                </span>
              )}
            </div>
            <h2 className="hero-spotlight-title cm-spotlight-title-compact">
              {spotlightMovie.title || spotlightMovie.name}
            </h2>
            <p className="hero-spotlight-overview">
              {spotlightMovie.overview}
            </p>
            <div className="row-actions">
              <Link
                to={`/movies/${spotlightMovie.id}`}
                className="button"
              >
                Explore Title
              </Link>
              <Link to="/assistant" className="button button-secondary">
                Ask CineMate AI
              </Link>
              {spotlightCandidates.length > 1 && (
                <button
                  type="button"
                  className="button button-secondary"
                  aria-label="Next trending spotlight"
                  onClick={() => setSpotlightOffset((prev) => prev + 1)}
                >
                  Next Spotlight
                </button>
              )}
            </div>
          </div>
        </section>
      )}

      {!debouncedQuery && !hasActiveFilters && !theatricalSpotlight.loading && !spotlightMovie && (
        <section className="hero-spotlight card" aria-label="Theatrical Spotlight Fallback">
          <div className="hero-spotlight-content stack-sm">
            <div className="hero-spotlight-meta">
              <span className="badge">Theatrical Spotlight</span>
            </div>
            <h2 className="hero-spotlight-title cm-spotlight-title-compact">
              No Major Theatrical Releases Verified Today
            </h2>
            <p className="hero-spotlight-overview">
              Explore movies currently in theatres below or ask CineMate AI for personalised recommendations.
            </p>
            <div className="row-actions">
              <Link to="/genres" className="button">
                Browse Genres
              </Link>
              <Link to="/assistant" className="button button-secondary">
                Ask CineMate AI
              </Link>
            </div>
          </div>
        </section>
      )}

      <section className="card stack">
        <div className="page-header">
          <div>
            <h1>Discover Movies</h1>
            <p className="muted">
              Explore trending, popular, upcoming, and theatre releases powered by TMDB.
            </p>
          </div>
          {(debouncedQuery || hasActiveFilters) && (
            <button type="button" className="button button-secondary" onClick={handleResetFilters}>
              Clear All
            </button>
          )}
        </div>

        <div className="filters-grid">
          <label className="field search-field">
            <span>Search</span>
            <input
              type="search"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search movies by title..."
              maxLength={100}
              aria-label="Search movies by title"
            />
          </label>

          <label className="field">
            <span>Genre</span>
            <select
              value={selectedGenre}
              onChange={(e) => {
                setSelectedGenre(e.target.value);
                setDiscoverPage(1);
              }}
              aria-label="Filter by genre"
            >
              <option value="">All Genres</option>
              {genres.map((genre) => (
                <option key={genre.id} value={String(genre.id)}>
                  {genre.name}
                </option>
              ))}
            </select>
          </label>

          <label className="field">
            <span>Release Year</span>
            <input
              type="number"
              min={1888}
              max={new Date().getUTCFullYear() + 5}
              value={yearInput}
              onChange={(e) => {
                setYearInput(e.target.value);
                setDiscoverPage(1);
                setSearchPage(1);
              }}
              placeholder="e.g. 2024"
              aria-label="Filter by release year"
            />
          </label>

          <label className="field">
            <span>Min Rating</span>
            <select
              value={minRating}
              onChange={(e) => {
                setMinRating(e.target.value);
                setDiscoverPage(1);
              }}
              disabled={Boolean(debouncedQuery)}
              aria-label="Filter by minimum rating"
            >
              <option value="">Any Rating</option>
              <option value="8">8.0+ ★</option>
              <option value="7">7.0+ ★</option>
              <option value="6">6.0+ ★</option>
            </select>
          </label>

          <label className="field">
            <span>Sort By</span>
            <select
              value={sortBy}
              onChange={(e) => {
                setSortBy(e.target.value);
                setDiscoverPage(1);
              }}
              disabled={Boolean(debouncedQuery)}
              aria-label="Sort movies"
            >
              {SORT_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </label>
        </div>

        {genresError && <small className="text-error">{genresError}</small>}

        {genres.length > 0 && (
          <div className="genre-chips" role="group" aria-label="Browse by genre">
            <button
              type="button"
              className={`chip ${selectedGenre === "" ? "chip-active" : ""}`}
              onClick={() => {
                setSelectedGenre("");
                setDiscoverPage(1);
              }}
            >
              All
            </button>
            {genres.slice(0, 12).map((genre) => (
              <button
                key={genre.id}
                type="button"
                className={`chip ${selectedGenre === String(genre.id) ? "chip-active" : ""}`}
                onClick={() => handleGenreChipClick(genre.id)}
              >
                {genre.name}
              </button>
            ))}
          </div>
        )}
      </section>

      {debouncedQuery && (
        <div className="stack-sm">
          {searchState.intent?.summary && (
            <div className="card stack-xs" style={{ padding: "0.75rem 1rem" }}>
              <span className="badge">Smart Discovery</span>
              <span className="muted">{searchState.intent.summary}</span>
            </div>
          )}
          {searchState.franchiseContext?.collection_name && searchState.relatedContinuations?.length > 0 && (
            <MovieSection
              title={`Related in ${searchState.franchiseContext.collection_name}`}
              movies={searchState.relatedContinuations}
              loading={false}
              error=""
              maxItems={8}
              layout="carousel"
            />
          )}
          <MovieSection
            title={`Search Results for "${debouncedQuery}"`}
            movies={searchState.items}
            loading={searchState.loading}
            error={searchState.error}
            emptyMessage={`No movies matched "${debouncedQuery}".`}
            maxItems={20}
            layout="grid"
          />
          {!searchState.loading && !searchState.error && searchState.totalPages > 1 && (
            <div className="pagination">
              <button
                type="button"
                className="button button-secondary"
                disabled={searchPage <= 1}
                onClick={() => setSearchPage((p) => Math.max(1, p - 1))}
              >
                Previous
              </button>
              <span className="muted">
                Page {searchState.page} of {searchState.totalPages}
              </span>
              <button
                type="button"
                className="button button-secondary"
                disabled={searchPage >= searchState.totalPages}
                onClick={() => setSearchPage((p) => p + 1)}
              >
                Next
              </button>
            </div>
          )}
        </div>
      )}

      {!debouncedQuery && hasActiveFilters && (
        <div className="stack-sm">
          <MovieSection
            title={activeGenreName ? `${activeGenreName} Movies` : "Filtered Movies"}
            movies={discoverState.items}
            loading={discoverState.loading}
            error={discoverState.error}
            emptyMessage="No movies matched the selected filters."
            maxItems={20}
            layout="grid"
          />
          {!discoverState.loading && !discoverState.error && discoverState.totalPages > 1 && (
            <div className="pagination">
              <button
                type="button"
                className="button button-secondary"
                disabled={discoverPage <= 1}
                onClick={() => setDiscoverPage((p) => Math.max(1, p - 1))}
              >
                Previous
              </button>
              <span className="muted">
                Page {discoverState.page} of {discoverState.totalPages}
              </span>
              <button
                type="button"
                className="button button-secondary"
                disabled={discoverPage >= discoverState.totalPages}
                onClick={() => setDiscoverPage((p) => p + 1)}
              >
                Next
              </button>
            </div>
          )}
        </div>
      )}

      {!debouncedQuery && !hasActiveFilters && (
        <>
          {isAuthenticated && <PersonalisedForYou />}

          <MovieSection
            title="Trending Movies"
            movies={trending.items}
            loading={trending.loading}
            error={trending.error}
            onRetry={() => loadTrending({ forceRefresh: true })}
            headerAction={
              <div className="toggle-group" role="group" aria-label="Trending time window">
                <button
                  type="button"
                  className={`chip ${trendingWindow === "day" ? "chip-active" : ""}`}
                  onClick={() => setTrendingWindow("day")}
                >
                  Today
                </button>
                <button
                  type="button"
                  className={`chip ${trendingWindow === "week" ? "chip-active" : ""}`}
                  onClick={() => setTrendingWindow("week")}
                >
                  This Week
                </button>
              </div>
            }
          />

          {curated.editor_picks.length > 0 && (
            <MovieSection
              title="Editor's Picks"
              movies={curated.editor_picks}
              loading={false}
              error=""
            />
          )}

          {curated.talk_of_the_town.length > 0 && (
            <MovieSection
              title="Talk Of The Town"
              movies={curated.talk_of_the_town}
              loading={false}
              error=""
            />
          )}

          <MovieSection
            title="Popular Movies"
            movies={popular.items}
            loading={popular.loading}
            error={popular.error}
            onRetry={() =>
              loadStaticSection(
                fetchPopularMovies,
                setPopular,
                "Failed to load popular movies.",
                { forceRefresh: true }
              )
            }
          />

          <MovieSection
            title="Now Playing"
            movies={nowPlaying.items}
            loading={nowPlaying.loading}
            error={nowPlaying.error}
            onRetry={() =>
              loadStaticSection(
                fetchNowPlayingMovies,
                setNowPlaying,
                "Failed to load now playing movies.",
                { forceRefresh: true }
              )
            }
          />

          <MovieSection
            title="Upcoming Movies"
            movies={upcoming.items}
            loading={upcoming.loading}
            error={upcoming.error}
            onRetry={() =>
              loadStaticSection(
                fetchUpcomingMovies,
                setUpcoming,
                "Failed to load upcoming movies.",
                { forceRefresh: true }
              )
            }
          />
        </>
      )}
    </div>
  );
}
