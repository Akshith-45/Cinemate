import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import {
  fetchMovieCredits,
  fetchMovieDetails,
  fetchMovieVideos,
  fetchMovieWatchProviders,
  fetchSimilarMovies,
  fetchTvDetails,
  fetchTvWatchProviders,
  getTmdbImageUrl,
  resolveProviderLogoUrl,
} from "../api/movieApi";
import AddToCollectionModal from "../components/AddToCollectionModal";
import MovieActivityControls from "../components/MovieActivityControls";
import MovieReviewsSection from "../components/MovieReviewsSection";
import MovieSection from "../components/MovieSection";
import { useAuth } from "../context/AuthContext";

const COMMON_REGIONS = ["IN", "US", "GB", "CA", "AU", "FR", "DE", "JP"];
const INTERMEDIARY_DOMAINS = ["themoviedb.org", "tmdb.org", "justwatch.com", "watchmode.com"];
const GENERIC_ROOT_PATHS = new Set([
  "",
  "/",
  "/in",
  "/us",
  "/gb",
  "/en",
  "/home",
  "/browse",
  "/movies",
  "/shows",
  "/tv",
  "/explore",
]);

function isIntermediaryHost(hostname) {
  const host = String(hostname || "").toLowerCase();
  return INTERMEDIARY_DOMAINS.some((domain) => host === domain || host.endsWith(`.${domain}`));
}

export function sanitizeExternalUrl(rawUrl) {
  if (typeof rawUrl !== "string") return null;
  const trimmed = rawUrl.trim();
  if (!trimmed || /\s/.test(trimmed)) return null;
  if (trimmed.toLowerCase().includes("paid plans only")) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    if (!parsed.hostname || !parsed.hostname.includes(".")) return null;
    if (isIntermediaryHost(parsed.hostname)) return null;

    const normalizedPath = (parsed.path || parsed.pathname || "").replace(/\/+$/, "").toLowerCase();
    if (GENERIC_ROOT_PATHS.has(normalizedPath) && !parsed.search) {
      return null;
    }
    return parsed.href;
  } catch {
    return null;
  }
}

export function normalizeWatchProviderPayload(data, fallbackCountry = "IN") {
  const country = data?.country || data?.region || fallbackCountry || "IN";
  const providersObj = data?.providers;
  const resultsObj = data?.results || {};

  const rawCategories = {
    subscription: providersObj?.subscription ?? resultsObj.flatrate ?? [],
    free: providersObj?.free ?? resultsObj.free ?? [],
    free_with_ads: providersObj?.free_with_ads ?? resultsObj.ads ?? [],
    rent: providersObj?.rent ?? resultsObj.rent ?? [],
    buy: providersObj?.buy ?? resultsObj.buy ?? [],
  };

  const categories = {};
  let totalCount = 0;
  let directLinksCount = 0;
  for (const [key, list] of Object.entries(rawCategories)) {
    const safeList = Array.isArray(list)
      ? list
          .filter((item) => item && item.provider_id && item.provider_name)
          .map((item) => {
            // Never fall back to TMDB or JustWatch links
            const directUrl = sanitizeExternalUrl(item.destination_url || item.web_url);
            if (directUrl) directLinksCount += 1;
            return {
              ...item,
              destination_url: directUrl,
              direct_link_available: Boolean(directUrl),
            };
          })
      : [];
    categories[key] = safeList;
    totalCount += safeList.length;
  }

  return {
    country,
    available: typeof data?.available === "boolean" ? data.available : totalCount > 0,
    totalCount,
    directLinksCount,
    categories,
    selectedSource: data?.selected_source || null,
    sourcesUsed: Array.isArray(data?.sources_used) ? data.sources_used : [],
    fallback: data?.fallback || null,
    lastUpdated: data?.last_updated || null,
    attribution: data?.attribution || null,
  };
}

function formatRuntime(minutes) {
  if (!minutes || typeof minutes !== "number") return "Runtime unavailable";
  const hrs = Math.floor(minutes / 60);
  const mins = minutes % 60;
  return hrs > 0 ? `${hrs}h ${mins}m` : `${mins}m`;
}

function selectTrailer(videos = []) {
  const youtubeVideos = videos.filter((v) => v.site === "YouTube" && v.key);
  return (
    youtubeVideos.find((v) => v.type === "Trailer" && v.official) ||
    youtubeVideos.find((v) => v.type === "Trailer") ||
    youtubeVideos.find((v) => v.type === "Teaser") ||
    null
  );
}

function ProviderFallbackIcon({ name }) {
  const initial = (String(name || "?").trim()[0] || "?").toUpperCase();
  return (
    <span className="provider-logo-fallback" aria-hidden="true">
      <svg
        width="14"
        height="14"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <rect x="2" y="4" width="20" height="14" rx="2" />
        <polygon points="10 8 15 11 10 14 10 8" fill="currentColor" stroke="none" />
        <line x1="8" y1="21" x2="16" y2="21" />
      </svg>
      <span className="sr-only">{initial}</span>
    </span>
  );
}

function ProviderLogoIcon({ provider }) {
  const logoUrl = resolveProviderLogoUrl(provider, "w92");
  const [imgFailed, setImgFailed] = useState(false);

  useEffect(() => {
    setImgFailed(false);
  }, [logoUrl]);

  if (!logoUrl || imgFailed) {
    return <ProviderFallbackIcon name={provider.provider_name} />;
  }

  return (
    <img
      src={logoUrl}
      alt={provider.provider_name}
      className="provider-logo"
      loading="lazy"
      onError={() => setImgFailed(true)}
    />
  );
}

function ProviderGroup({ label, items = [], title = "this title" }) {
  if (!items || items.length === 0) return null;
  return (
    <div className="stack-sm">
      <span className="muted provider-group-label">{label}</span>
      <div className="provider-list">
        {items.map((provider) => {
          const href = sanitizeExternalUrl(provider.destination_url);
          const itemKey = `${label}-${provider.canonical_id || provider.provider_id}-${provider.provider_name}`;
          const content = (
            <>
              <ProviderLogoIcon provider={provider} />
              <span className="provider-name">{provider.provider_name}</span>
              {!href && <span className="provider-status-tag">Direct link unavailable</span>}
            </>
          );

          if (href) {
            return (
              <a
                key={itemKey}
                href={href}
                target="_blank"
                rel="noopener noreferrer"
                className="provider-pill provider-pill-link"
                aria-label={`Watch ${title} on ${provider.provider_name}`}
              >
                {content}
              </a>
            );
          }

          return (
            <div
              key={itemKey}
              className="provider-pill provider-pill-unavailable"
              aria-disabled="true"
              title="Direct title link unavailable"
            >
              {content}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export default function MovieDetailsPage({ mediaType: propMediaType }) {
  const { tmdbId } = useParams();
  const [searchParams] = useSearchParams();
  const { user } = useAuth();

  const resolvedMediaType =
    propMediaType === "tv" || searchParams.get("type") === "tv" ? "tv" : "movie";

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [movie, setMovie] = useState(null);
  const [credits, setCredits] = useState({ cast: [], crew: [] });
  const [videos, setVideos] = useState([]);
  const [similar, setSimilar] = useState({ items: [], error: "" });
  const [watchRegion, setWatchRegion] = useState("");
  const [watchData, setWatchData] = useState({
    country: "IN",
    categories: { subscription: [], free: [], free_with_ads: [], rent: [], buy: [] },
    totalCount: 0,
    directLinksCount: 0,
    sourcesUsed: [],
    lastUpdated: null,
    attribution: null,
    loading: true,
    error: "",
  });
  const [reloadCount, setReloadCount] = useState(0);
  const [collectionModalOpen, setCollectionModalOpen] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    const forceRefresh = reloadCount > 0;
    setLoading(true);
    setError("");
    setMovie(null);
    setCredits({ cast: [], crew: [] });
    setVideos([]);
    setSimilar({ items: [], error: "" });

    async function loadDetails() {
      try {
        const detailsRes =
          resolvedMediaType === "tv"
            ? await fetchTvDetails(
                tmdbId,
                { append_to_response: "credits,videos,similar" },
                { signal: controller.signal, forceRefresh }
              )
            : await fetchMovieDetails(
                tmdbId,
                { append_to_response: "credits,videos,similar" },
                { signal: controller.signal, forceRefresh }
              );

        if (controller.signal.aborted) return;

        const detailsData = detailsRes.data || {};
        setMovie(detailsData);

        if (detailsData.credits) {
          setCredits(detailsData.credits);
        }
        if (detailsData.videos?.results) {
          setVideos(detailsData.videos.results);
        }
        if (detailsData.similar?.results) {
          setSimilar({ items: detailsData.similar.results, error: "" });
        }

        if (resolvedMediaType === "movie") {
          const fallbackTasks = [];
          if (!detailsData.credits) {
            fallbackTasks.push(
              fetchMovieCredits(tmdbId, {}, { signal: controller.signal, forceRefresh }).then(
                (res) => ({ kind: "credits", res })
              )
            );
          }
          if (!detailsData.videos) {
            fallbackTasks.push(
              fetchMovieVideos(tmdbId, {}, { signal: controller.signal, forceRefresh }).then(
                (res) => ({ kind: "videos", res })
              )
            );
          }
          if (!detailsData.similar) {
            fallbackTasks.push(
              fetchSimilarMovies(
                tmdbId,
                { page: 1 },
                { signal: controller.signal, forceRefresh }
              ).then((res) => ({ kind: "similar", res }))
            );
          }

          if (fallbackTasks.length > 0) {
            const settled = await Promise.allSettled(fallbackTasks);
            if (controller.signal.aborted) return;
            for (const entry of settled) {
              if (entry.status !== "fulfilled") continue;
              const { kind, res } = entry.value;
              if (kind === "credits") setCredits(res.data || { cast: [], crew: [] });
              if (kind === "videos") setVideos(res.data?.results || []);
              if (kind === "similar") setSimilar({ items: res.data?.results || [], error: "" });
            }
          }
        }

        setLoading(false);
      } catch (err) {
        if (controller.signal.aborted || err.code === "REQUEST_ABORTED") return;
        setError(err.message || "Unable to load title details.");
        setLoading(false);
      }
    }

    loadDetails();
    return () => controller.abort();
  }, [tmdbId, resolvedMediaType, reloadCount]);

  useEffect(() => {
    const controller = new AbortController();
    const requestedRegion = watchRegion || user?.preferred_country || "IN";

    setWatchData((prev) => ({ ...prev, loading: true, error: "" }));

    const fetcher =
      resolvedMediaType === "tv" ? fetchTvWatchProviders : fetchMovieWatchProviders;

    fetcher(tmdbId, { country: requestedRegion }, { signal: controller.signal })
      .then((res) => {
        if (controller.signal.aborted) return;
        const normalized = normalizeWatchProviderPayload(
          res.data,
          requestedRegion || "IN"
        );
        setWatchData({
          ...normalized,
          loading: false,
          error: "",
        });
      })
      .catch((err) => {
        if (controller.signal.aborted || err.code === "REQUEST_ABORTED") return;
        setWatchData((prev) => ({
          ...prev,
          loading: false,
          error: err.message || "Unable to load streaming availability.",
        }));
      });

    return () => controller.abort();
  }, [tmdbId, resolvedMediaType, watchRegion, user?.preferred_country]);

  if (loading) {
    return (
      <div className="stack">
        <div className="card skeleton-hero" aria-busy="true">
          <div className="skeleton-line skeleton-line-lg" />
          <div className="skeleton-line" />
          <div className="skeleton-line skeleton-line-sm" />
        </div>
      </div>
    );
  }

  if (error || !movie) {
    return (
      <div className="card stack">
        <div className="alert alert-error section-error" role="alert">
          <span>{error || "Title not found."}</span>
          <button
            type="button"
            className="button button-secondary"
            onClick={() => setReloadCount((c) => c + 1)}
          >
            Retry
          </button>
        </div>
        <div>
          <Link to="/" className="button">
            Back to Discover
          </Link>
        </div>
      </div>
    );
  }

  const displayTitle = movie.title || movie.name || "Untitled";
  const rawReleaseDate = movie.release_date || movie.first_air_date || "";
  const releaseDate = rawReleaseDate || "Release date TBA";
  const todayIso = new Date().toISOString().slice(0, 10);
  const statusLower = String(movie.status || "").trim().toLowerCase();
  const isUpcoming =
    (Boolean(rawReleaseDate) && rawReleaseDate.slice(0, 10) > todayIso) ||
    ["planned", "in production", "post production", "rumored"].includes(statusLower);
  const releaseYear = rawReleaseDate ? Number(rawReleaseDate.slice(0, 4)) || null : null;
  const genreIds = Array.isArray(movie.genres)
    ? movie.genres.map((g) => g.id).filter((id) => typeof id === "number")
    : [];
  const runtimeMinutes =
    typeof movie.runtime === "number"
      ? movie.runtime
      : Array.isArray(movie.episode_run_time) && typeof movie.episode_run_time[0] === "number"
        ? movie.episode_run_time[0]
        : null;
  const backdropUrl = getTmdbImageUrl(movie.backdrop_path, "w1280");
  const posterUrl = getTmdbImageUrl(movie.poster_path, "w500");
  const directors =
    resolvedMediaType === "tv"
      ? movie.created_by || []
      : (credits.crew || []).filter((member) => member.job === "Director");
  const topCast = (credits.cast || []).slice(0, 12);
  const trailer = selectTrailer(videos);
  const { categories, attribution, sourcesUsed } = watchData;
  const hasAnyProviders = watchData.totalCount > 0;
  const watchmodeUsed = Boolean(
    attribution?.watchmode?.used ?? sourcesUsed?.includes("watchmode")
  );
  const tmdbUsed = Boolean(
    attribution?.tmdb?.used ?? (!watchmodeUsed || sourcesUsed?.includes("tmdb"))
  );

  return (
    <div className="stack-lg">
      <div>
        <Link to="/" className="nav-link">
          &larr; Back to Discover
        </Link>
      </div>

      <section className="details-hero card">
        {backdropUrl && (
          <div
            className="details-backdrop"
            style={{ backgroundImage: `url(${backdropUrl})` }}
            aria-hidden="true"
          />
        )}

        <div className="details-hero-content">
          <div className="details-poster-wrap">
            {posterUrl ? (
              <img src={posterUrl} alt={displayTitle} className="details-poster" />
            ) : (
              <div className="movie-poster-fallback">No Poster</div>
            )}
          </div>

          <div className="stack">
            <div>
              <h1 className="details-title">{displayTitle}</h1>
              {movie.tagline && <p className="muted">{movie.tagline}</p>}
            </div>

            <div className="meta-row">
              <span>{releaseDate}</span>
              <span>&middot;</span>
              <span>{formatRuntime(runtimeMinutes)}</span>
              {directors.length > 0 && (
                <>
                  <span>&middot;</span>
                  <span>
                    {resolvedMediaType === "tv" ? "Created by " : "Directed by "}
                    {directors.map((d, idx) => (
                      <span key={d.id || d.name}>
                        {idx > 0 ? ", " : ""}
                        {d.id ? (
                          <Link to={`/people/${d.id}`} className="nav-link">
                            <strong>{d.name}</strong>
                          </Link>
                        ) : (
                          <strong>{d.name}</strong>
                        )}
                      </span>
                    ))}
                  </span>
                </>
              )}
            </div>

            {movie.genres?.length > 0 && (
              <div className="genre-chips">
                {movie.genres.map((genre) => (
                  <span key={genre.id} className="badge badge-neutral">
                    {genre.name}
                  </span>
                ))}
              </div>
            )}

            <p className="overview-text">
              {movie.overview || "No overview is available for this title."}
            </p>

            <MovieActivityControls
              tmdbId={tmdbId}
              mediaType={resolvedMediaType}
              isUpcoming={isUpcoming}
              releaseDateLabel={rawReleaseDate}
              onOpenAddToCollection={() => setCollectionModalOpen(true)}
            />
          </div>
        </div>
      </section>

      <div className="details-two-col">
        <section className="card stack">
          <div className="section-header">
            <h2>Where to Watch ({watchData.country})</h2>
            <select
              value={watchRegion || watchData.country}
              onChange={(e) => setWatchRegion(e.target.value)}
              aria-label="Select country for streaming availability"
              className="compact-select"
            >
              {Array.from(
                new Set([watchData.country, ...COMMON_REGIONS].filter(Boolean))
              ).map((code) => (
                <option key={code} value={code}>
                  {code}
                </option>
              ))}
            </select>
          </div>

          {watchData.loading && <p className="muted">Checking streaming availability...</p>}

          {!watchData.loading && watchData.error && (
            <div className="alert alert-error" role="alert">
              {watchData.error}
            </div>
          )}

          {!watchData.loading && !watchData.error && !hasAnyProviders && (
            <p className="muted">
              No subscription, free, rental, or purchase providers listed for{" "}
              {watchData.country}.
            </p>
          )}

          {!watchData.loading && !watchData.error && hasAnyProviders && (
            <div className="stack">
              <ProviderGroup
                label="Subscription"
                items={categories.subscription}
                title={displayTitle}
              />
              <ProviderGroup
                label="Free"
                items={categories.free}
                title={displayTitle}
              />
              <ProviderGroup
                label="Free with Ads"
                items={categories.free_with_ads}
                title={displayTitle}
              />
              <ProviderGroup
                label="Rent"
                items={categories.rent}
                title={displayTitle}
              />
              <ProviderGroup
                label="Buy"
                items={categories.buy}
                title={displayTitle}
              />
              <small className="muted">
                {watchmodeUsed && (
                  <>
                    Streaming data powered by{" "}
                    <a
                      href={attribution?.watchmode?.url || "https://www.watchmode.com"}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      Watchmode
                    </a>
                    {tmdbUsed ? " · " : "."}
                  </>
                )}
                {tmdbUsed && (
                  <>
                    Availability &amp; logos via{" "}
                    <a
                      href={attribution?.tmdb?.url || "https://www.themoviedb.org"}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      TMDB
                    </a>
                    .
                  </>
                )}
              </small>
            </div>
          )}
        </section>

        <section className="card stack">
          <h2>Trailer</h2>
          {trailer ? (
            <div className="trailer-frame-wrap">
              <iframe
                src={`https://www.youtube-nocookie.com/embed/${trailer.key}`}
                title={`${displayTitle} Trailer`}
                allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                allowFullScreen
                className="trailer-frame"
              />
            </div>
          ) : (
            <p className="muted">No trailer is available for this title.</p>
          )}
        </section>
      </div>

      <section className="card stack">
        <h2>Top Cast</h2>
        {topCast.length === 0 ? (
          <p className="muted">Cast information is unavailable.</p>
        ) : (
          <div className="cast-grid">
            {topCast.map((person) => {
              const profileUrl = getTmdbImageUrl(person.profile_path, "w185");
              return (
                <Link
                  key={`${person.id}-${person.cast_id || person.credit_id}`}
                  to={`/people/${person.id}`}
                  className="cast-card cast-card-link"
                >
                  {profileUrl ? (
                    <img
                      src={profileUrl}
                      alt={person.name}
                      className="cast-avatar"
                      loading="lazy"
                    />
                  ) : (
                    <div className="cast-avatar-fallback" aria-hidden="true">
                      {(person.name || "?")[0]}
                    </div>
                  )}
                  <div className="cast-info">
                    <strong className="cast-name">{person.name}</strong>
                    <span className="muted cast-role">{person.character || "Cast"}</span>
                  </div>
                </Link>
              );
            })}
          </div>
        )}
      </section>

      <MovieSection
        title={resolvedMediaType === "tv" ? "Similar Shows" : "Similar Movies"}
        movies={similar.items}
        error={similar.error}
        emptyMessage="No similar titles found."
        maxItems={12}
      />

      <MovieReviewsSection
        tmdbId={tmdbId}
        mediaType={resolvedMediaType}
        movieTitle={displayTitle}
        isUpcoming={isUpcoming}
        releaseDateLabel={rawReleaseDate}
      />

      <AddToCollectionModal
        isOpen={collectionModalOpen}
        onClose={() => setCollectionModalOpen(false)}
        tmdbId={tmdbId}
        mediaType={resolvedMediaType}
        title={displayTitle}
        releaseYear={releaseYear}
        posterPath={movie.poster_path || null}
        genreIds={genreIds}
      />
    </div>
  );
}
