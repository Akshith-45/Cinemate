import { useEffect, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import {
  fetchIntelligentSimilar,
  fetchMovieCredits,
  fetchMovieDetails,
  fetchMovieVideos,
  fetchMovieWatchProviders,
  fetchSimilarMovies,
  fetchTvDetails,
  fetchTvSeasonDetails,
  fetchTvWatchProviders,
  getTmdbImageUrl,
  peekIntelligentSimilar,
  resolveProviderLogoUrl,
} from "../api/movieApi";
import {
  fetchTvShowProgress,
  markTvEpisodeWatched,
  unmarkTvEpisodeWatched,
} from "../api/activityApi";
import AddToCollectionModal from "../components/AddToCollectionModal";
import ShareMediaModal from "../components/ShareMediaModal";
import DatePill from "../components/DatePill";
import MovieActivityControls from "../components/MovieActivityControls";
import MovieReviewsSection from "../components/MovieReviewsSection";
import MovieSection from "../components/MovieSection";
import UnifiedRecommendationSkeleton from "../components/UnifiedRecommendationSkeleton";
import { useAuth } from "../context/AuthContext";
import { formatLongDate } from "../utils/dateFormat";
import { COMMON_REGIONS, DEFAULT_COUNTRY, resolvePreferredCountry } from "../utils/regionConfig";

const EPISODES_PAGE_SIZE = 50;

const UNRELEASED_STATUSES = new Set([
  "planned",
  "in production",
  "post production",
  "rumored",
  "canceled",
  "cancelled",
]);

function isReleasedRecommendationItem(item) {
  if (!item || typeof item !== "object") return false;
  const status = String(item.status || "").trim().toLowerCase();
  if (UNRELEASED_STATUSES.has(status)) return false;
  const rawDate = String(item.release_date || item.first_air_date || "").trim();
  if (!/^\d{4}-\d{2}-\d{2}/.test(rawDate)) return false;
  const todayIso = new Date().toISOString().slice(0, 10);
  return rawDate.slice(0, 10) <= todayIso;
}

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

  const currentSourceKey = `${resolvedMediaType}:${tmdbId}`;

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [movie, setMovie] = useState(null);
  const [credits, setCredits] = useState({ cast: [], crew: [] });
  const [videos, setVideos] = useState([]);
  const [similar, setSimilar] = useState({ items: [], error: "" });
  const [intelligentSimilar, setIntelligentSimilar] = useState({
    loading: true,
    items: [],
    target: null,
    error: "",
    sourceKey: currentSourceKey,
  });
  const [watchRegion, setWatchRegion] = useState("");
  const [watchData, setWatchData] = useState({
    country: DEFAULT_COUNTRY,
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
  const [recRetryCount, setRecRetryCount] = useState(0);
  const [watchRetryCount, setWatchRetryCount] = useState(0);
  const [selectedSeasonNumber, setSelectedSeasonNumber] = useState(null);
  const [seasonRetryCount, setSeasonRetryCount] = useState(0);
  const [visibleEpisodeCount, setVisibleEpisodeCount] = useState(EPISODES_PAGE_SIZE);
  const [seasonDetails, setSeasonDetails] = useState({
    loading: false,
    error: "",
    data: null,
    seasonNumber: null,
  });
  const [tvProgress, setTvProgress] = useState(null);
  const [episodeBusyKey, setEpisodeBusyKey] = useState("");
  const [collectionModalOpen, setCollectionModalOpen] = useState(false);
  const [shareModalOpen, setShareModalOpen] = useState(false);
  const recSeqRef = useRef(0);
  const watchSeqRef = useRef(0);
  const seasonSeqRef = useRef(0);

  useEffect(() => {
    const controller = new AbortController();
    const forceRecRefresh = reloadCount > 0 || recRetryCount > 0;
    const recSeq = ++recSeqRef.current;

    const extractUnified = (payload) => {
      const raw = Array.isArray(payload?.items)
        ? payload.items
        : (payload?.sections || []).flatMap((sec) => sec.items || []);
      return raw.filter(isReleasedRecommendationItem);
    };

    const cachedRec = !forceRecRefresh
      ? peekIntelligentSimilar(tmdbId, resolvedMediaType, { limit: 6 })
      : null;

    if (cachedRec?.data) {
      setIntelligentSimilar({
        loading: false,
        items: extractUnified(cachedRec.data),
        relatedContent: cachedRec.data.related_content || [],
        target: cachedRec.data.target || null,
        error: "",
        sourceKey: currentSourceKey,
      });
    } else {
      setIntelligentSimilar({
        loading: true,
        items: [],
        relatedContent: [],
        target: null,
        error: "",
        sourceKey: currentSourceKey,
      });
    }

    fetchIntelligentSimilar(
      tmdbId,
      resolvedMediaType,
      { limit: 6 },
      {
        signal: controller.signal,
        forceRefresh: forceRecRefresh,
        onRevalidate: (freshRes) => {
          if (controller.signal.aborted || recSeqRef.current !== recSeq) return;
          const freshPayload = freshRes?.data || {};
          setIntelligentSimilar({
            loading: false,
            items: extractUnified(freshPayload),
            relatedContent: freshPayload.related_content || [],
            target: freshPayload.target || null,
            error: "",
            sourceKey: currentSourceKey,
          });
        },
      }
    )
      .then((res) => {
        if (controller.signal.aborted || recSeqRef.current !== recSeq) return;
        const payload = res?.data || {};
        setIntelligentSimilar({
          loading: false,
          items: extractUnified(payload),
          relatedContent: payload.related_content || [],
          target: payload.target || null,
          error: "",
          sourceKey: currentSourceKey,
        });
      })
      .catch((err) => {
        if (!controller.signal.aborted && recSeqRef.current === recSeq && err?.code !== "REQUEST_ABORTED") {
          setIntelligentSimilar((prev) =>
            prev.sourceKey === currentSourceKey && prev.items.length > 0
              ? { ...prev, loading: false }
              : {
                  loading: false,
                  items: [],
                  relatedContent: [],
                  target: null,
                  error: err?.message || "Unable to load recommendations right now.",
                  sourceKey: currentSourceKey,
                }
          );
        }
      });

    return () => controller.abort();
  }, [tmdbId, resolvedMediaType, currentSourceKey, reloadCount, recRetryCount]);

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
          setSimilar({
            items: detailsData.similar.results.filter(isReleasedRecommendationItem),
            error: "",
          });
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
    setSelectedSeasonNumber(null);
    setSeasonDetails({ loading: false, error: "", data: null, seasonNumber: null });
  }, [tmdbId, resolvedMediaType]);

  useEffect(() => {
    if (resolvedMediaType !== "tv" || !movie) return;
    const rawSeasons = Array.isArray(movie.seasons) ? movie.seasons : [];
    if (rawSeasons.length === 0) return;

    const hasSelected =
      selectedSeasonNumber !== null &&
      rawSeasons.some((s) => Number(s?.season_number) === Number(selectedSeasonNumber));
    if (hasSelected) return;

    const regular = rawSeasons
      .filter((s) => Number(s?.season_number) > 0)
      .sort((a, b) => Number(a.season_number) - Number(b.season_number));
    const defaultSeason = regular[0] || rawSeasons[0];
    if (defaultSeason && typeof defaultSeason.season_number === "number") {
      setSelectedSeasonNumber(defaultSeason.season_number);
    }
  }, [resolvedMediaType, movie, selectedSeasonNumber]);

  useEffect(() => {
    if (resolvedMediaType !== "tv" || selectedSeasonNumber === null || !tmdbId) return;
    const controller = new AbortController();
    const seq = ++seasonSeqRef.current;
    const forceRefresh = seasonRetryCount > 0;
    setVisibleEpisodeCount(EPISODES_PAGE_SIZE);

    setSeasonDetails((prev) => ({
      loading: true,
      error: "",
      data: prev.seasonNumber === selectedSeasonNumber ? prev.data : null,
      seasonNumber: selectedSeasonNumber,
    }));

    fetchTvSeasonDetails(tmdbId, selectedSeasonNumber, {}, { signal: controller.signal, forceRefresh })
      .then((res) => {
        if (controller.signal.aborted || seasonSeqRef.current !== seq) return;
        setSeasonDetails({
          loading: false,
          error: "",
          data: res?.data || null,
          seasonNumber: selectedSeasonNumber,
        });
      })
      .catch((err) => {
        if (err?.name === "AbortError" || controller.signal.aborted || seasonSeqRef.current !== seq) {
          return;
        }
        setSeasonDetails({
          loading: false,
          error: err?.message || "Failed to load episodes for this season.",
          data: null,
          seasonNumber: selectedSeasonNumber,
        });
      });

    return () => controller.abort();
  }, [resolvedMediaType, tmdbId, selectedSeasonNumber, seasonRetryCount]);

  useEffect(() => {
    const controller = new AbortController();
    const requestedRegion = watchRegion || resolvePreferredCountry(user);
    const watchTargetKey = `${resolvedMediaType}:${tmdbId}:${requestedRegion}`;
    const watchSeq = ++watchSeqRef.current;
    const forceWatchRefresh = watchRetryCount > 0;

    setWatchData((prev) =>
      prev.targetKey === watchTargetKey && prev.totalCount > 0
        ? { ...prev, loading: forceWatchRefresh, error: "" }
        : {
            country: requestedRegion,
            categories: { subscription: [], free: [], free_with_ads: [], rent: [], buy: [] },
            totalCount: 0,
            directLinksCount: 0,
            sourcesUsed: [],
            lastUpdated: null,
            attribution: null,
            loading: true,
            error: "",
            targetKey: watchTargetKey,
          }
    );

    const fetcher =
      resolvedMediaType === "tv" ? fetchTvWatchProviders : fetchMovieWatchProviders;

    fetcher(
      tmdbId,
      { country: requestedRegion },
      {
        signal: controller.signal,
        forceRefresh: forceWatchRefresh,
        onRevalidate: (freshRes) => {
          if (controller.signal.aborted || watchSeqRef.current !== watchSeq) return;
          const normalized = normalizeWatchProviderPayload(
            freshRes?.data,
            requestedRegion || "IN"
          );
          setWatchData({
            ...normalized,
            loading: false,
            error: "",
            targetKey: watchTargetKey,
          });
        },
      }
    )
      .then((res) => {
        if (controller.signal.aborted || watchSeqRef.current !== watchSeq) return;
        const normalized = normalizeWatchProviderPayload(
          res.data,
          requestedRegion || "IN"
        );
        setWatchData({
          ...normalized,
          loading: false,
          error: "",
          targetKey: watchTargetKey,
        });
      })
      .catch((err) => {
        if (
          controller.signal.aborted ||
          err.code === "REQUEST_ABORTED" ||
          watchSeqRef.current !== watchSeq
        ) {
          return;
        }
        setWatchData((prev) =>
          prev.targetKey === watchTargetKey && prev.totalCount > 0
            ? { ...prev, loading: false }
            : {
                ...prev,
                country: requestedRegion,
                loading: false,
                error: err.message || "Unable to load streaming availability.",
                targetKey: watchTargetKey,
              }
        );
      });

    return () => controller.abort();
  }, [tmdbId, resolvedMediaType, watchRegion, user?.preferred_country, watchRetryCount]);

  useEffect(() => {
    if (resolvedMediaType !== "tv" || !user?.id || !tmdbId) {
      setTvProgress(null);
      return undefined;
    }
    const controller = new AbortController();
    fetchTvShowProgress(tmdbId, { signal: controller.signal })
      .then((prog) => {
        if (!controller.signal.aborted) {
          setTvProgress(prog || null);
        }
      })
      .catch(() => {});
    return () => controller.abort();
  }, [resolvedMediaType, user?.id, tmdbId]);

  async function handleToggleEpisodeWatched(seasonNum, episodeNum, currentlyWatched) {
    const key = `${seasonNum}:${episodeNum}`;
    if (episodeBusyKey) return;
    setEpisodeBusyKey(key);
    try {
      const res = currentlyWatched
        ? await unmarkTvEpisodeWatched(tmdbId, seasonNum, episodeNum)
        : await markTvEpisodeWatched(tmdbId, seasonNum, episodeNum);
      if (res?.progress) {
        setTvProgress(res.progress);
      }
    } catch {
      // Non-blocking; leave previous state intact
    } finally {
      setEpisodeBusyKey("");
    }
  }

  if (loading) {
    return (
      <div className="stack-lg">
        <div className="card skeleton-hero" aria-busy="true">
          <div className="skeleton-line skeleton-line-lg" />
          <div className="skeleton-line" />
          <div className="skeleton-line skeleton-line-sm" />
        </div>
        <section className="stack-md" aria-label="Intelligent Recommendations">
          <UnifiedRecommendationSkeleton count={6} />
        </section>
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
  const releaseDate = formatLongDate(rawReleaseDate, "Release date TBA");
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
  const rawSeasons = resolvedMediaType === "tv" && Array.isArray(movie.seasons) ? movie.seasons : [];
  const sortedSeasons = [...rawSeasons].sort((a, b) => {
    const aNum = Number(a?.season_number ?? 0);
    const bNum = Number(b?.season_number ?? 0);
    if (aNum === 0 && bNum !== 0) return 1;
    if (bNum === 0 && aNum !== 0) return -1;
    return aNum - bNum;
  });
  const totalSeasonsCount =
    typeof movie.number_of_seasons === "number"
      ? movie.number_of_seasons
      : sortedSeasons.filter((s) => Number(s?.season_number) > 0).length;
  const totalEpisodesCount =
    typeof movie.number_of_episodes === "number"
      ? movie.number_of_episodes
      : sortedSeasons.reduce((sum, s) => sum + (Number(s?.episode_count) || 0), 0);
  const activeSeasonMeta =
    sortedSeasons.find((s) => Number(s?.season_number) === Number(selectedSeasonNumber)) || null;
  const episodesList = Array.isArray(seasonDetails.data?.episodes)
    ? seasonDetails.data.episodes
    : [];
  const visibleEpisodes = episodesList.slice(0, visibleEpisodeCount);
  const remainingEpisodesCount = Math.max(0, episodesList.length - visibleEpisodes.length);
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
        <Link to="/" className="cm-back-link">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <line x1="19" y1="12" x2="5" y2="12" />
            <polyline points="12 19 5 12 12 5" />
          </svg>
          <span>Back to Discover</span>
        </Link>
      </div>

      <section className="details-hero card">
        {backdropUrl && (
          <>
            <div
              className="details-backdrop"
              style={{ backgroundImage: `url(${backdropUrl})` }}
              aria-hidden="true"
            />
            <div className="details-backdrop-scrim" aria-hidden="true" />
          </>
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
              {movie.tagline && <p className="details-tagline">{movie.tagline}</p>}
            </div>

            <div className="details-meta-pills" aria-label="Title metadata">
              <span className="details-meta-pill">
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <rect x="3" y="4" width="18" height="18" rx="2" ry="2" />
                  <line x1="16" y1="2" x2="16" y2="6" />
                  <line x1="8" y1="2" x2="8" y2="6" />
                  <line x1="3" y1="10" x2="21" y2="10" />
                </svg>
                <span>{releaseDate}</span>
              </span>

              {runtimeMinutes !== null && (
                <span className="details-meta-pill">
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <circle cx="12" cy="12" r="10" />
                    <polyline points="12 6 12 12 16 14" />
                  </svg>
                  <span>{formatRuntime(runtimeMinutes)}</span>
                </span>
              )}

              {resolvedMediaType === "tv" && (totalSeasonsCount > 0 || totalEpisodesCount > 0) && (
                <span className="details-meta-pill" data-testid="tv-seasons-summary-pill">
                  <span>
                    {totalSeasonsCount} {totalSeasonsCount === 1 ? "Season" : "Seasons"}
                    {totalEpisodesCount > 0
                      ? ` · ${totalEpisodesCount} ${totalEpisodesCount === 1 ? "Episode" : "Episodes"}`
                      : ""}
                  </span>
                </span>
              )}

              {directors.length > 0 && (
                <span className="details-meta-pill">
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" />
                    <circle cx="12" cy="7" r="4" />
                  </svg>
                  <span>
                    {resolvedMediaType === "tv" ? "Created by " : "Directed by "}
                    {directors.map((d, idx) => (
                      <span key={d.id || d.name}>
                        {idx > 0 ? ", " : ""}
                        {d.id ? (
                          <Link to={`/people/${d.id}`} className="cm-person-link">
                            {d.name}
                          </Link>
                        ) : (
                          <strong>{d.name}</strong>
                        )}
                      </span>
                    ))}
                  </span>
                </span>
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

            <p className="details-synopsis">
              {movie.overview || "No overview is available for this title."}
            </p>

            <MovieActivityControls
              tmdbId={tmdbId}
              mediaType={resolvedMediaType}
              isUpcoming={isUpcoming}
              releaseDateLabel={rawReleaseDate}
              onOpenAddToCollection={() => setCollectionModalOpen(true)}
              onOpenShare={() => setShareModalOpen(true)}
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

          {watchData.loading && (
            <div className="provider-list" aria-busy="true" aria-label="Loading streaming providers" data-testid="watch-providers-skeleton">
              {Array.from({ length: 4 }).map((_, idx) => (
                <div
                  key={idx}
                  className="skeleton-pill"
                  style={{ width: "8.5rem", height: "2.25rem", borderRadius: "8px" }}
                />
              ))}
            </div>
          )}

          {!watchData.loading && watchData.error && (
            <div className="alert alert-error section-error" role="alert">
              <span>{watchData.error}</span>
              <button
                type="button"
                className="button button-secondary button-sm"
                onClick={() => setWatchRetryCount((c) => c + 1)}
              >
                Retry
              </button>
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

      {resolvedMediaType === "tv" && (
        <section className="card stack" aria-label="Seasons and Episodes" data-testid="tv-seasons-section">
          <div className="section-header">
            <div>
              <h2>Seasons &amp; Episodes</h2>
              <p className="muted" style={{ margin: "0.2rem 0 0" }}>
                {totalSeasonsCount} {totalSeasonsCount === 1 ? "Season" : "Seasons"} ·{" "}
                {totalEpisodesCount} {totalEpisodesCount === 1 ? "Episode" : "Episodes"}
                {tvProgress && (
                  <>
                    {" "}· {tvProgress.episodes_watched_count} / {tvProgress.total_released_episodes} watched
                    {tvProgress.specials_watched_count > 0
                      ? ` (${tvProgress.specials_watched_count} Specials)`
                      : ""}
                  </>
                )}
              </p>
            </div>
            {tvProgress?.show_completed && (
              <span className="badge">Completed</span>
            )}
          </div>

          {sortedSeasons.length === 0 ? (
            <p className="muted">No season information is available for this series.</p>
          ) : (
            <>
              <div className="seasons-grid" role="tablist" aria-label="Select season">
                {sortedSeasons.map((season) => {
                  const sNum = Number(season.season_number);
                  const isSpecials = sNum === 0;
                  const isActive = Number(selectedSeasonNumber) === sNum;
                  const seasonPoster = getTmdbImageUrl(season.poster_path, "w185");
                  const seasonTitle = season.name || (isSpecials ? "Specials" : `Season ${sNum}`);
                  const epCount = Number(season.episode_count) || 0;
                  const airDateLabel = season.air_date
                    ? formatLongDate(season.air_date, "")
                    : "";

                  return (
                    <button
                      key={season.id ?? `season-${sNum}`}
                      type="button"
                      role="tab"
                      aria-selected={isActive}
                      className={`season-card ${isActive ? "is-active" : ""} ${isSpecials ? "is-specials" : ""}`}
                      onClick={() => {
                        setSeasonRetryCount(0);
                        setSelectedSeasonNumber(sNum);
                      }}
                    >
                      {seasonPoster ? (
                        <img
                          src={seasonPoster}
                          alt={seasonTitle}
                          className="season-card-poster"
                          width="56"
                          height="84"
                          loading="lazy"
                        />
                      ) : (
                        <div className="season-card-poster season-card-poster-fallback" aria-hidden="true">
                          {isSpecials ? "SP" : `S${sNum}`}
                        </div>
                      )}
                      <div className="season-card-body">
                        <div className="season-card-title-row">
                          <strong className="season-card-title">{seasonTitle}</strong>
                          {isSpecials && <span className="badge badge-neutral">Specials</span>}
                        </div>
                        <span className="muted season-card-meta">
                          {epCount} {epCount === 1 ? "episode" : "episodes"}
                          {airDateLabel ? ` · ${airDateLabel}` : ""}
                        </span>
                        {season.overview && (
                          <p className="muted season-card-overview">{season.overview}</p>
                        )}
                      </div>
                    </button>
                  );
                })}
              </div>

              {activeSeasonMeta && (
                <div className="episodes-panel stack">
                  <div className="section-header">
                    <div>
                      <h3>
                        {activeSeasonMeta.name ||
                          (Number(activeSeasonMeta.season_number) === 0
                            ? "Specials"
                            : `Season ${activeSeasonMeta.season_number}`)}
                      </h3>
                      {activeSeasonMeta.overview && (
                        <p className="muted" style={{ margin: "0.25rem 0 0" }}>
                          {activeSeasonMeta.overview}
                        </p>
                      )}
                    </div>
                  </div>

                  {seasonDetails.loading && (
                    <div className="episodes-list" aria-busy="true" aria-label="Loading episodes">
                      {Array.from({ length: 3 }).map((_, idx) => (
                        <div
                          key={idx}
                          className="episode-card skeleton-pill"
                          style={{ height: "5.5rem", width: "100%" }}
                        />
                      ))}
                    </div>
                  )}

                  {!seasonDetails.loading && seasonDetails.error && (
                    <div className="alert alert-error section-error" role="alert">
                      <span>{seasonDetails.error}</span>
                      <button
                        type="button"
                        className="button button-secondary button-sm"
                        onClick={() => setSeasonRetryCount((c) => c + 1)}
                      >
                        Retry
                      </button>
                    </div>
                  )}

                  {!seasonDetails.loading && !seasonDetails.error && episodesList.length === 0 && (
                    <p className="muted">No episodes listed for this season yet.</p>
                  )}

                  {!seasonDetails.loading && !seasonDetails.error && episodesList.length > 0 && (
                    <>
                      <div className="episodes-list">
                        {visibleEpisodes.map((ep) => {
                        const stillUrl = getTmdbImageUrl(ep.still_path, "w300");
                        const epDate = ep.air_date ? formatLongDate(ep.air_date, "") : "";
                        const epRuntime =
                          typeof ep.runtime === "number" && ep.runtime > 0
                            ? formatRuntime(ep.runtime)
                            : "";
                        return (
                          <article
                            key={ep.id ?? `ep-${ep.episode_number}`}
                            className="episode-card"
                          >
                            {stillUrl ? (
                              <img
                                src={stillUrl}
                                alt={ep.name || `Episode ${ep.episode_number}`}
                                className="episode-still"
                                width="160"
                                height="90"
                                loading="lazy"
                              />
                            ) : (
                              <div className="episode-still episode-still-fallback" aria-hidden="true">
                                E{ep.episode_number}
                              </div>
                            )}
                            <div className="episode-body">
                              <div className="episode-header">
                                <span className="badge badge-neutral">
                                  E{ep.episode_number}
                                </span>
                                <strong className="episode-title">
                                  {ep.name || `Episode ${ep.episode_number}`}
                                </strong>
                                {user?.id && (() => {
                                  const sNum = Number(selectedSeasonNumber);
                                  const watchedList = tvProgress?.watched_episodes_by_season?.[String(sNum)] || [];
                                  const isEpWatched = watchedList.includes(Number(ep.episode_number));
                                  const isReleasedEp = !ep.air_date || isDateReleased(ep.air_date);
                                  const busy = episodeBusyKey === `${sNum}:${ep.episode_number}`;
                                  return (
                                    <button
                                      type="button"
                                      className={`button button-sm ${isEpWatched ? "" : "button-secondary"}`}
                                      style={{ marginLeft: "auto" }}
                                      disabled={!isReleasedEp || busy}
                                      aria-pressed={isEpWatched}
                                      onClick={() =>
                                        handleToggleEpisodeWatched(sNum, ep.episode_number, isEpWatched)
                                      }
                                    >
                                      {busy
                                        ? "Saving..."
                                        : !isReleasedEp
                                          ? "Unreleased"
                                          : isEpWatched
                                            ? "Watched ✓"
                                            : "Mark Watched"}
                                    </button>
                                  );
                                })()}
                              </div>
                              {(epDate || epRuntime) && (
                                <div className="muted episode-meta">
                                  {[epDate, epRuntime].filter(Boolean).join(" · ")}
                                </div>
                              )}
                              <p className="muted episode-overview">
                                {ep.overview || "No episode synopsis available."}
                              </p>
                            </div>
                          </article>
                        );
                      })}
                      </div>
                      {remainingEpisodesCount > 0 && (
                        <div>
                          <button
                            type="button"
                            className="button button-secondary"
                            onClick={() =>
                              setVisibleEpisodeCount((count) => count + EPISODES_PAGE_SIZE)
                            }
                          >
                            Show More Episodes ({remainingEpisodesCount} remaining)
                          </button>
                        </div>
                      )}
                    </>
                  )}
                </div>
              )}
            </>
          )}
        </section>
      )}

      {intelligentSimilar.loading &&
      (intelligentSimilar.sourceKey !== currentSourceKey || intelligentSimilar.items.length === 0) ? (
        <section className="stack-md" aria-label="Intelligent Recommendations">
          <div className="section-header">
            <div>
              <h2>{resolvedMediaType === "tv" ? "Similar TV Shows" : "Similar Movies"}</h2>
              <p className="muted" style={{ margin: "0.2rem 0 0" }}>
                Ranked by franchise continuity, universe, characters, director, cast &amp; language
              </p>
            </div>
          </div>
          <UnifiedRecommendationSkeleton count={6} />
        </section>
      ) : intelligentSimilar.error && intelligentSimilar.items.length === 0 ? (
        <section className="stack-md" aria-label="Intelligent Recommendations">
          <div className="section-header">
            <h2>{resolvedMediaType === "tv" ? "Similar TV Shows" : "Similar Movies"}</h2>
          </div>
          <div className="alert alert-error section-error" role="alert">
            <span>{intelligentSimilar.error}</span>
            <button
              type="button"
              className="button button-secondary button-sm"
              onClick={() => setRecRetryCount((c) => c + 1)}
            >
              Retry
            </button>
          </div>
        </section>
      ) : intelligentSimilar.sourceKey === currentSourceKey && intelligentSimilar.items.length > 0 ? (
        <section className="stack-md" aria-label="Intelligent Recommendations">
          <div className="section-header">
            <div>
              <h2>{resolvedMediaType === "tv" ? "Similar TV Shows" : "Similar Movies"}</h2>
              <p className="muted" style={{ margin: "0.2rem 0 0" }}>
                {intelligentSimilar.target?.collection?.name
                  ? `Part of ${intelligentSimilar.target.collection.name} · Ranked by franchise continuity, director, cast & tone`
                  : "Ranked by franchise continuity, universe, characters, director, cast & language"}
              </p>
            </div>
          </div>

          <div className="unified-rec-grid">
            {intelligentSimilar.items.map((item) => {
              const itemPoster = getTmdbImageUrl(item.poster_path, "w342");
              const itemPath =
                item.media_type === "tv" ? `/tv/${item.tmdb_id}` : `/movies/${item.tmdb_id}`;
              const rawItemDate = item.release_date || item.first_air_date || "";
              const itemFallback = item.release_year ? String(item.release_year) : "TBA";
              const secondaryNote =
                Array.isArray(item.secondary_relationships) && item.secondary_relationships.length > 0
                  ? `${item.explanation} (Also: ${item.secondary_relationships.join(", ")})`
                  : item.explanation;
              return (
                <Link
                  key={`unified-${item.media_type}-${item.tmdb_id}`}
                  to={itemPath}
                  className="movie-card intelligent-rec-card"
                  title={secondaryNote || item.title}
                >
                  <div className="movie-poster-wrap">
                    {itemPoster ? (
                      <img
                        src={itemPoster}
                        alt={item.title}
                        className="movie-poster"
                        loading="lazy"
                      />
                    ) : (
                      <div className="movie-poster-fallback" aria-hidden="true">
                        <span>No Poster</span>
                      </div>
                    )}
                    {Number(item.cinemate_rating_count || 0) > 0 &&
                      typeof (item.cinemate_rating_avg ?? item.cinemate_average_rating) === "number" &&
                      (item.cinemate_rating_avg ?? item.cinemate_average_rating) > 0 && (
                        <span className="movie-rating-pill">
                          <span className="movie-rating-star" aria-hidden="true">&#9733;</span>{" "}
                          {(item.cinemate_rating_avg ?? item.cinemate_average_rating).toFixed(1)}
                        </span>
                      )}
                  </div>
                  <div className="movie-card-body stack-xs">
                    <span
                      className={`relationship-badge relationship-badge--${item.relationship_type || "default"}`}
                    >
                      {item.relationship_label}
                    </span>
                    <h4 className="movie-card-title" title={item.title}>
                      {item.title}
                    </h4>
                    <div className="cm-card-meta-row">
                      <DatePill date={rawItemDate} fallback={itemFallback} />
                      <div className="cm-card-meta-badges">
                        <span className="cm-type-pill">
                          {item.media_type === "tv" ? "TV" : "Movie"}
                        </span>
                        {item.is_watched && (
                          <span className="cm-type-pill">Watched</span>
                        )}
                        {!item.is_watched && item.in_watchlist && (
                          <span className="cm-type-pill">Watchlist</span>
                        )}
                      </div>
                    </div>
                    {item.explanation && (
                      <p className="intelligent-rec-expl">
                        {item.explanation}
                      </p>
                    )}
                  </div>
                </Link>
              );
            })}
          </div>
        </section>
      ) : similar.items.length > 0 ? (
        <MovieSection
          title={resolvedMediaType === "tv" ? "Similar TV Shows" : "Similar Movies"}
          movies={similar.items}
          maxItems={12}
        />
      ) : null}

      {intelligentSimilar.sourceKey === currentSourceKey &&
        Array.isArray(intelligentSimilar.relatedContent) &&
        intelligentSimilar.relatedContent.length > 0 && (
          <section className="stack-md" aria-label="Related Content">
            <div className="section-header">
              <div>
                <h2>Related Content</h2>
                <p className="muted" style={{ margin: "0.2rem 0 0" }}>
                  Cross-media specials, documentaries, and related titles
                </p>
              </div>
            </div>
            <div className="unified-rec-grid">
              {intelligentSimilar.relatedContent.map((item) => {
                const itemPoster = getTmdbImageUrl(item.poster_path, "w342");
                const itemPath =
                  item.media_type === "tv" ? `/tv/${item.tmdb_id}` : `/movies/${item.tmdb_id}`;
                const rawItemDate = item.release_date || item.first_air_date || "";
                const itemFallback = item.release_year ? String(item.release_year) : "TBA";
                return (
                  <Link
                    key={`related-${item.media_type}-${item.tmdb_id}`}
                    to={itemPath}
                    className="movie-card intelligent-rec-card"
                    title={item.explanation || item.title}
                  >
                    <div className="movie-poster-wrap">
                      {itemPoster ? (
                        <img
                          src={itemPoster}
                          alt={item.title}
                          className="movie-poster"
                          loading="lazy"
                        />
                      ) : (
                        <div className="movie-poster-fallback" aria-hidden="true">
                          <span>No Poster</span>
                        </div>
                      )}
                    </div>
                    <div className="movie-card-body stack-xs">
                      {item.relationship_label && (
                        <span
                          className={`relationship-badge relationship-badge--${item.relationship_type || "default"}`}
                        >
                          {item.relationship_label}
                        </span>
                      )}
                      <h4 className="movie-card-title" title={item.title}>
                        {item.title}
                      </h4>
                      <div className="cm-card-meta-row">
                        <DatePill date={rawItemDate} fallback={itemFallback} />
                        <div className="cm-card-meta-badges">
                          <span className="cm-type-pill">
                            {item.media_type === "tv" ? "TV" : "Movie"}
                          </span>
                        </div>
                      </div>
                      {item.explanation && (
                        <p className="intelligent-rec-expl">{item.explanation}</p>
                      )}
                    </div>
                  </Link>
                );
              })}
            </div>
          </section>
        )}

      <MovieReviewsSection
        tmdbId={tmdbId}
        mediaType={resolvedMediaType}
        movieTitle={displayTitle}
        isUpcoming={isUpcoming}
        releaseDateLabel={rawReleaseDate}
        initialCommentsReviewId={searchParams.get("review") || ""}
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

      <ShareMediaModal
        isOpen={shareModalOpen}
        onClose={() => setShareModalOpen(false)}
        tmdbId={tmdbId}
        mediaType={resolvedMediaType}
        title={displayTitle}
        posterPath={movie.poster_path || null}
        releaseDate={rawReleaseDate}
        releaseYear={releaseYear}
        genres={movie.genres || []}
      />
    </div>
  );
}
