import { apiRequest } from "./client";
import {
  getCachedMediaSummary,
  getMediaKey,
  normalizeMediaType,
  peekCachedResponse,
  seedMediaSummaries,
} from "./requestCache";

const TMDB_IMAGE_BASE_URL = "https://image.tmdb.org/t/p";
const CATALOG_CACHE_TTL_MS = 5 * 60 * 1000;
const GENRES_CACHE_TTL_MS = 30 * 60 * 1000;

export function isSafeImagePathOrUrl(rawValue) {
  if (!rawValue || typeof rawValue !== "string") return false;
  const trimmed = rawValue.trim();
  if (!trimmed || /\s/.test(trimmed)) return false;
  if (trimmed.toLowerCase().includes("paid plans only")) return false;
  if (/^(https?:)?\/\//i.test(trimmed)) {
    try {
      const parsed = new URL(trimmed);
      return (
        (parsed.protocol === "http:" || parsed.protocol === "https:") &&
        Boolean(parsed.hostname && parsed.hostname.includes(".")) &&
        Boolean(parsed.pathname && parsed.pathname !== "/")
      );
    } catch {
      return false;
    }
  }
  return /^\/[A-Za-z0-9][A-Za-z0-9_.\-/]*\.(png|jpe?g|webp|svg)$/i.test(trimmed) && !trimmed.includes("..");
}

export function getTmdbImageUrl(path, size = "w500") {
  if (!isSafeImagePathOrUrl(path)) return null;
  const trimmed = path.trim();
  if (/^https?:\/\//i.test(trimmed)) {
    return trimmed;
  }
  const normalized = trimmed.startsWith("/") ? trimmed : `/${trimmed}`;
  return `${TMDB_IMAGE_BASE_URL}/${size}${normalized}`;
}

export function resolveProviderLogoUrl(provider, size = "w92") {
  if (!provider || typeof provider !== "object") return null;
  return getTmdbImageUrl(provider.logo_url, size) || getTmdbImageUrl(provider.logo_path, size);
}

function buildQuery(params = {}) {
  const search = new URLSearchParams();
  for (const key of Object.keys(params).sort()) {
    const value = params[key];
    if (value === undefined || value === null) continue;
    if (Array.isArray(value)) {
      if (value.length === 0) continue;
      search.set(key, value.join(","));
      continue;
    }
    const str = String(value).trim();
    if (!str) continue;
    search.set(key, str);
  }
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

function cachedMovieRequest(path, { ttlMs = CATALOG_CACHE_TTL_MS, cacheKey, ...options } = {}) {
  return apiRequest(path, {
    dedupe: true,
    cacheTtlMs: ttlMs,
    cacheKey,
    ...options,
  });
}

export async function searchMovies({ query, page, year, language, region } = {}, options = {}) {
  const res = await cachedMovieRequest(
    `/movies/search${buildQuery({ query, page, year, language, region })}`,
    options
  );
  seedMediaSummaries(res?.data?.results, "movie");
  return res;
}

export async function searchTv(
  { query, page, year, first_air_date_year, language } = {},
  options = {}
) {
  const res = await cachedMovieRequest(
    `/movies/search/tv${buildQuery({ query, page, year, first_air_date_year, language })}`,
    options
  );
  seedMediaSummaries(res?.data?.results, "tv");
  return res;
}

export async function searchMulti({ query, page, language, region } = {}, options = {}) {
  const res = await cachedMovieRequest(
    `/movies/search/multi${buildQuery({ query, page, language, region })}`,
    options
  );
  seedMediaSummaries(res?.data?.results, "movie");
  return res;
}

export async function fetchTrending({ media_type, time_window, page, language } = {}, options = {}) {
  const res = await cachedMovieRequest(
    `/movies/trending${buildQuery({ media_type, time_window, page, language })}`,
    {
      ...options,
      timeoutMs: options.timeoutMs ?? 25000,
    }
  );
  seedMediaSummaries(res?.data?.results, media_type === "tv" ? "tv" : "movie");
  return res;
}

export async function fetchPopularMovies({ page, language, region } = {}, options = {}) {
  const res = await cachedMovieRequest(
    `/movies/popular${buildQuery({ page, language, region })}`,
    options
  );
  seedMediaSummaries(res?.data?.results, "movie");
  return res;
}

export async function fetchUpcomingMovies({ page, language, region } = {}, options = {}) {
  const res = await cachedMovieRequest(
    `/movies/upcoming${buildQuery({ page, language, region })}`,
    options
  );
  seedMediaSummaries(res?.data?.results, "movie");
  return res;
}

export async function fetchNowPlayingMovies({ page, language, region } = {}, options = {}) {
  const res = await cachedMovieRequest(
    `/movies/now-playing${buildQuery({ page, language, region })}`,
    options
  );
  seedMediaSummaries(res?.data?.results, "movie");
  return res;
}

export async function fetchCuratedCatalog(options = {}) {
  return cachedMovieRequest("/catalog/curated", options);
}

export async function fetchTheatricalSpotlight({ region = "IN", language } = {}, options = {}) {
  return cachedMovieRequest(
    `/catalog/theatrical-spotlight${buildQuery({ region, language })}`,
    {
      staleTtlMs: 30 * 60 * 1000,
      ...options,
      timeoutMs: options.timeoutMs ?? 25000,
    }
  );
}

export async function searchIntelligentMovies(
  { query, page, year, language, region, media_type, with_original_language } = {},
  options = {}
) {
  const res = await cachedMovieRequest(
    `/movies/search/intelligent${buildQuery({
      query,
      page,
      year,
      language,
      region,
      media_type,
      with_original_language,
    })}`,
    options
  );
  seedMediaSummaries(res?.data?.results, media_type === "tv" ? "tv" : "movie");
  return res;
}

export function getIntelligentSimilarCacheKey(tmdbId, mediaType = "movie", { limit = 6 } = {}) {
  return `GET:/catalog/intelligent-similar${buildQuery({ tmdb_id: tmdbId, media_type: mediaType, limit })}`;
}

export function peekIntelligentSimilar(tmdbId, mediaType = "movie", { limit = 6 } = {}) {
  return peekCachedResponse(getIntelligentSimilarCacheKey(tmdbId, mediaType, { limit }));
}

export async function fetchIntelligentSimilar(
  tmdbId,
  mediaType = "movie",
  { limit = 8 } = {},
  options = {}
) {
  const path = `/catalog/intelligent-similar${buildQuery({ tmdb_id: tmdbId, media_type: mediaType, limit })}`;
  const res = await cachedMovieRequest(path, {
    staleTtlMs: 15 * 60 * 1000,
    persist: true,
    ...options,
  });
  if (Array.isArray(res?.data?.items)) {
    seedMediaSummaries(res.data.items, mediaType);
  }
  const sections = res?.data?.sections || [];
  for (const sec of sections) {
    seedMediaSummaries(sec.items, mediaType);
  }
  return res;
}

export async function discoverMovies(
  {
    page,
    sort_by,
    sortBy,
    year,
    genre_ids,
    genreIds,
    language,
    with_original_language,
    region,
    min_vote_average,
    min_vote_count,
  } = {},
  options = {}
) {
  const resolvedGenres = genre_ids ?? genreIds;
  const normalizedGenres = Array.isArray(resolvedGenres) ? resolvedGenres.join(",") : resolvedGenres;
  const resolvedSort = sort_by ?? sortBy;
  const qs = buildQuery({
    page,
    sort_by: resolvedSort,
    year,
    genre_ids: normalizedGenres,
    language,
    with_original_language,
    region,
    min_vote_average,
    min_vote_count,
  });
  const res = await cachedMovieRequest(`/movies/discover${qs}`, {
    cacheKey: `movies:discover${qs}`,
    ...options,
  });
  seedMediaSummaries(res?.data?.results, "movie");
  return res;
}

export function fetchMovieGenres({ language } = {}, options = {}) {
  return cachedMovieRequest(`/movies/genres${buildQuery({ language })}`, {
    ttlMs: GENRES_CACHE_TTL_MS,
    ...options,
  });
}

export function fetchTvGenres({ language } = {}, options = {}) {
  return cachedMovieRequest(`/movies/genres/tv${buildQuery({ language })}`, {
    ttlMs: GENRES_CACHE_TTL_MS,
    ...options,
  });
}

export async function fetchMovieDetails(
  tmdbId,
  { language, append_to_response } = {},
  options = {}
) {
  const qs = buildQuery({ language, append_to_response });
  const cacheKey = `${getMediaKey("movie", tmdbId)}:details${qs}`;
  const res = await cachedMovieRequest(`/movies/${encodeURIComponent(tmdbId)}${qs}`, {
    cacheKey,
    timeoutMs: options.timeoutMs ?? 25000,
    ...options,
  });
  if (res?.data) {
    seedMediaSummaries([res.data], "movie");
    if (res.data.similar?.results) {
      seedMediaSummaries(res.data.similar.results, "movie");
    }
  }
  return res;
}

export function fetchMovieCredits(tmdbId, { language } = {}, options = {}) {
  const qs = buildQuery({ language });
  return cachedMovieRequest(`/movies/${encodeURIComponent(tmdbId)}/credits${qs}`, {
    cacheKey: `${getMediaKey("movie", tmdbId)}:credits${qs}`,
    ...options,
  });
}

export function fetchMovieVideos(tmdbId, { language } = {}, options = {}) {
  const qs = buildQuery({ language });
  return cachedMovieRequest(`/movies/${encodeURIComponent(tmdbId)}/videos${qs}`, {
    cacheKey: `${getMediaKey("movie", tmdbId)}:videos${qs}`,
    ...options,
  });
}

export async function fetchSimilarMovies(tmdbId, { page, language } = {}, options = {}) {
  const qs = buildQuery({ page, language });
  const res = await cachedMovieRequest(`/movies/${encodeURIComponent(tmdbId)}/similar${qs}`, {
    cacheKey: `${getMediaKey("movie", tmdbId)}:similar${qs}`,
    ...options,
  });
  seedMediaSummaries(res?.data?.results, "movie");
  return res;
}

export async function fetchMovieRecommendations(tmdbId, { page, language } = {}, options = {}) {
  const qs = buildQuery({ page, language });
  const res = await cachedMovieRequest(
    `/movies/${encodeURIComponent(tmdbId)}/recommendations${qs}`,
    {
      cacheKey: `${getMediaKey("movie", tmdbId)}:recommendations${qs}`,
      ...options,
    }
  );
  seedMediaSummaries(res?.data?.results, "movie");
  return res;
}

export function fetchMovieWatchProviders(tmdbId, { country, region } = {}, options = {}) {
  const effectiveCountry = country || region;
  const qs = buildQuery({ country: effectiveCountry });
  return cachedMovieRequest(`/movies/${encodeURIComponent(tmdbId)}/watch-providers${qs}`, {
    cacheKey: `${getMediaKey("movie", tmdbId)}:watch-providers${qs}`,
    timeoutMs: 25000,
    staleTtlMs: 15 * 60 * 1000,
    ...options,
  });
}

export async function fetchTvDetails(
  tmdbId,
  { language, append_to_response } = {},
  options = {}
) {
  const qs = buildQuery({ language, append_to_response });
  const cacheKey = `${getMediaKey("tv", tmdbId)}:details${qs}`;
  const res = await cachedMovieRequest(`/tv/${encodeURIComponent(tmdbId)}${qs}`, {
    cacheKey,
    timeoutMs: options.timeoutMs ?? 25000,
    ...options,
  });
  if (res?.data) {
    seedMediaSummaries([res.data], "tv");
    if (res.data.similar?.results) {
      seedMediaSummaries(res.data.similar.results, "tv");
    }
  }
  return res;
}

export function fetchTvWatchProviders(tmdbId, { country, region } = {}, options = {}) {
  const effectiveCountry = country || region;
  const qs = buildQuery({ country: effectiveCountry });
  return cachedMovieRequest(`/tv/${encodeURIComponent(tmdbId)}/watch-providers${qs}`, {
    cacheKey: `${getMediaKey("tv", tmdbId)}:watch-providers${qs}`,
    timeoutMs: 25000,
    staleTtlMs: 15 * 60 * 1000,
    ...options,
  });
}

export function fetchTvSeasonDetails(tmdbId, seasonNumber, { language } = {}, options = {}) {
  const qs = buildQuery({ language });
  return cachedMovieRequest(
    `/tv/${encodeURIComponent(tmdbId)}/seasons/${encodeURIComponent(seasonNumber)}${qs}`,
    {
      cacheKey: `${getMediaKey("tv", tmdbId)}:season:${seasonNumber}${qs}`,
      ttlMs: CATALOG_CACHE_TTL_MS,
      timeoutMs: options.timeoutMs ?? 25000,
      ...options,
    }
  );
}

/**
 * Resolve lightweight summary metadata for a card without extra HTTP calls when
 * the item was already fetched by any discovery or detail endpoint.
 */
export async function fetchMediaSummary(tmdbId, { mediaType = "movie" } = {}, options = {}) {
  const normalizedType = normalizeMediaType(mediaType);
  const cached = getCachedMediaSummary(normalizedType, tmdbId);
  if (cached && !options.forceRefresh) {
    return cached;
  }
  const res =
    normalizedType === "tv"
      ? await fetchTvDetails(tmdbId, {}, options)
      : await fetchMovieDetails(tmdbId, {}, options);
  return getCachedMediaSummary(normalizedType, tmdbId) || res?.data || null;
}

export function discoverTv(
  {
    page = 1,
    genre_ids,
    genreIds,
    year,
    sort_by,
    sortBy = "popularity.desc",
    language,
    with_original_language,
    min_vote_average,
    vote_average_gte,
  } = {},
  options = {}
) {
  const resolvedGenres = genre_ids ?? genreIds;
  const normalizedGenres = Array.isArray(resolvedGenres) ? resolvedGenres.join(",") : resolvedGenres;
  const resolvedSort = sort_by ?? sortBy;
  const qs = buildQuery({
    page,
    genre_ids: normalizedGenres,
    year,
    sort_by: resolvedSort,
    language,
    with_original_language,
    min_vote_average: min_vote_average ?? vote_average_gte,
  });
  return cachedMovieRequest(`/tv/discover${qs}`, {
    cacheKey: `tv:discover${qs}`,
    ttlMs: CATALOG_CACHE_TTL_MS,
    ...options,
  });
}

export function searchPeople({ query, page = 1, language } = {}, options = {}) {
  const qs = buildQuery({ query, page, language });
  return cachedMovieRequest(`/people/search${qs}`, {
    cacheKey: `people:search${qs}`,
    ttlMs: CATALOG_CACHE_TTL_MS,
    ...options,
  });
}

export function fetchPersonDetails(personId, { language } = {}, options = {}) {
  const qs = buildQuery({ language });
  return cachedMovieRequest(`/people/${encodeURIComponent(personId)}${qs}`, {
    cacheKey: `people:detail:${personId}${qs}`,
    ttlMs: CATALOG_CACHE_TTL_MS,
    ...options,
  });
}
