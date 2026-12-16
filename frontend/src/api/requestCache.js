/**
 * Shared frontend API cache, in-flight request deduplication, 429 cooldown
 * protection, and normalized movie/TV entity store.
 */

const DEFAULT_CACHE_TTL_MS = 5 * 60 * 1000; // 5 minutes
const DEFAULT_ERROR_COOLDOWN_MS = 4000;
const MAX_RETRY_AFTER_COOLDOWN_MS = 60 * 1000;
const MAX_CACHE_ENTRIES = 300;

const responseCache = new Map();
const inFlightRequests = new Map();
const cooldownRegistry = new Map();
const mediaSummaryCache = new Map();

const metrics = {
  networkRequests: 0,
  cacheHits: 0,
  dedupHits: 0,
  cooldownBlocks: 0,
};

export function getRequestMetrics() {
  return { ...metrics };
}

export function resetRequestMetrics() {
  metrics.networkRequests = 0;
  metrics.cacheHits = 0;
  metrics.dedupHits = 0;
  metrics.cooldownBlocks = 0;
}

export function normalizeMediaType(mediaType) {
  return String(mediaType || "movie").trim().toLowerCase() === "tv" ? "tv" : "movie";
}

export function getMediaKey(mediaType, tmdbId) {
  const normalizedType = normalizeMediaType(mediaType);
  return `${normalizedType}:${String(tmdbId).trim()}`;
}

function pruneMapIfNeeded(map, maxEntries = MAX_CACHE_ENTRIES) {
  if (map.size <= maxEntries) return;
  const now = Date.now();
  for (const [k, entry] of map.entries()) {
    if (entry.expiresAt <= now) {
      map.delete(k);
    }
  }
  while (map.size > maxEntries) {
    const oldestKey = map.keys().next().value;
    if (oldestKey === undefined) break;
    map.delete(oldestKey);
  }
}

export function raceWithAbort(promise, signal) {
  if (!signal) return promise;
  if (signal.aborted) {
    const abortErr = new Error("Request was cancelled.");
    abortErr.name = "ApiError";
    abortErr.code = "REQUEST_ABORTED";
    return Promise.reject(abortErr);
  }
  return new Promise((resolve, reject) => {
    const onAbort = () => {
      const abortErr = new Error("Request was cancelled.");
      abortErr.name = "ApiError";
      abortErr.code = "REQUEST_ABORTED";
      reject(abortErr);
    };
    signal.addEventListener("abort", onAbort, { once: true });
    promise.then(
      (val) => {
        signal.removeEventListener("abort", onAbort);
        resolve(val);
      },
      (err) => {
        signal.removeEventListener("abort", onAbort);
        reject(err);
      }
    );
  });
}

export function seedMediaSummaries(items, defaultMediaType = "movie", ttlMs = DEFAULT_CACHE_TTL_MS) {
  if (!Array.isArray(items) || ttlMs <= 0) return;
  const expiresAt = Date.now() + ttlMs;
  for (const item of items) {
    if (!item || item.id === undefined || item.id === null) continue;
    if (item.media_type === "person") continue;
    const itemType = normalizeMediaType(item.media_type || defaultMediaType);
    const title = item.title || item.name;
    if (!title) continue;
    const key = getMediaKey(itemType, item.id);
    mediaSummaryCache.set(key, {
      data: {
        id: item.id,
        media_type: itemType,
        title: item.title || item.name || "Untitled",
        name: item.name || item.title || "Untitled",
        poster_path: item.poster_path ?? null,
        backdrop_path: item.backdrop_path ?? null,
        release_date: item.release_date || item.first_air_date || "",
        first_air_date: item.first_air_date || item.release_date || "",
        genre_ids: Array.isArray(item.genre_ids)
          ? item.genre_ids
          : Array.isArray(item.genres)
            ? item.genres.map((g) => g.id).filter(Boolean)
            : [],
        vote_average: item.vote_average ?? null,
      },
      expiresAt,
    });
  }
  pruneMapIfNeeded(mediaSummaryCache);
}

export function getCachedMediaSummary(mediaType, tmdbId) {
  const key = getMediaKey(mediaType, tmdbId);
  const entry = mediaSummaryCache.get(key);
  if (!entry) return null;
  if (entry.expiresAt <= Date.now()) {
    mediaSummaryCache.delete(key);
    return null;
  }
  return entry.data;
}

export function runCachedGet(
  cacheKey,
  fetcher,
  {
    ttlMs = DEFAULT_CACHE_TTL_MS,
    forceRefresh = false,
    signal = undefined,
    cooldownMs = DEFAULT_ERROR_COOLDOWN_MS,
  } = {}
) {
  if (signal?.aborted) {
    return raceWithAbort(Promise.resolve(null), signal);
  }

  const now = Date.now();
  if (!forceRefresh) {
    if (ttlMs > 0) {
      const cached = responseCache.get(cacheKey);
      if (cached) {
        if (cached.expiresAt > now) {
          metrics.cacheHits += 1;
          return raceWithAbort(Promise.resolve(cached.data), signal);
        }
        responseCache.delete(cacheKey);
      }
    }

    const cooling = cooldownRegistry.get(cacheKey);
    if (cooling) {
      if (cooling.until > now) {
        metrics.cooldownBlocks += 1;
        return raceWithAbort(Promise.reject(cooling.error), signal);
      }
      cooldownRegistry.delete(cacheKey);
    }
  } else {
    cooldownRegistry.delete(cacheKey);
  }

  const existingFlight = inFlightRequests.get(cacheKey);
  if (existingFlight) {
    metrics.dedupHits += 1;
    return raceWithAbort(existingFlight, signal);
  }

  metrics.networkRequests += 1;
  const flightPromise = Promise.resolve()
    .then(() => fetcher())
    .then((result) => {
      cooldownRegistry.delete(cacheKey);
      if (ttlMs > 0) {
        responseCache.set(cacheKey, {
          data: result,
          expiresAt: Date.now() + ttlMs,
        });
        pruneMapIfNeeded(responseCache);
      }
      return result;
    })
    .catch((err) => {
      if (err?.code !== "REQUEST_ABORTED") {
        const retryWaitMs =
          typeof err?.retryAfter === "number" && err.retryAfter > 0
            ? Math.min(err.retryAfter * 1000, MAX_RETRY_AFTER_COOLDOWN_MS)
            : cooldownMs;
        if (retryWaitMs > 0) {
          cooldownRegistry.set(cacheKey, {
            until: Date.now() + retryWaitMs,
            error: err,
          });
        }
      }
      throw err;
    })
    .finally(() => {
      if (inFlightRequests.get(cacheKey) === flightPromise) {
        inFlightRequests.delete(cacheKey);
      }
    });

  inFlightRequests.set(cacheKey, flightPromise);
  return raceWithAbort(flightPromise, signal);
}

export function invalidateCache(prefix = "") {
  if (!prefix) {
    responseCache.clear();
    cooldownRegistry.clear();
    mediaSummaryCache.clear();
    return;
  }
  for (const k of responseCache.keys()) {
    if (k.startsWith(prefix)) responseCache.delete(k);
  }
  for (const k of cooldownRegistry.keys()) {
    if (k.startsWith(prefix)) cooldownRegistry.delete(k);
  }
}
