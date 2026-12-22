/**
 * Shared frontend API cache, in-flight request deduplication, 429 cooldown
 * protection, and normalized movie/TV entity store.
 */

const DEFAULT_CACHE_TTL_MS = 5 * 60 * 1000; // 5 minutes
const DEFAULT_ERROR_COOLDOWN_MS = 4000;
const MAX_RETRY_AFTER_COOLDOWN_MS = 60 * 1000;
const MAX_CACHE_ENTRIES = 300;
const SESSION_STORAGE_PREFIX = "cm_rc_v1:";

const responseCache = new Map();
const inFlightRequests = new Map();
const cooldownRegistry = new Map();
const mediaSummaryCache = new Map();

function readPersistedCache(cacheKey) {
  if (typeof window === "undefined" || !window.sessionStorage) return null;
  try {
    const raw = window.sessionStorage.getItem(`${SESSION_STORAGE_PREFIX}${cacheKey}`);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || !("data" in parsed)) return null;
    return parsed;
  } catch {
    return null;
  }
}

function writePersistedCache(cacheKey, entry) {
  if (typeof window === "undefined" || !window.sessionStorage) return;
  try {
    window.sessionStorage.setItem(`${SESSION_STORAGE_PREFIX}${cacheKey}`, JSON.stringify(entry));
  } catch {
    // Ignore storage quota or private-mode errors
  }
}

function clearPersistedCache(prefix = "") {
  if (typeof window === "undefined" || !window.sessionStorage) return;
  try {
    const toRemove = [];
    for (let i = 0; i < window.sessionStorage.length; i += 1) {
      const k = window.sessionStorage.key(i);
      if (!k || !k.startsWith(SESSION_STORAGE_PREFIX)) continue;
      const rawKey = k.slice(SESSION_STORAGE_PREFIX.length);
      if (!prefix || rawKey.startsWith(prefix)) {
        toRemove.push(k);
      }
    }
    for (const k of toRemove) {
      window.sessionStorage.removeItem(k);
    }
  } catch {
    // Ignore storage access errors
  }
}

export function peekCachedResponse(cacheKey, { allowStale = true } = {}) {
  const now = Date.now();
  let cached = responseCache.get(cacheKey);
  if (!cached) {
    cached = readPersistedCache(cacheKey);
    if (cached) {
      responseCache.set(cacheKey, cached);
    }
  }
  if (!cached) return null;
  if (cached.expiresAt > now) return cached.data;
  if (allowStale && cached.staleUntil && cached.staleUntil > now) return cached.data;
  return null;
}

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
    staleTtlMs = 0,
    persist = false,
    forceRefresh = false,
    signal = undefined,
    cooldownMs = DEFAULT_ERROR_COOLDOWN_MS,
    onRevalidate = undefined,
  } = {}
) {
  if (signal?.aborted) {
    return raceWithAbort(Promise.resolve(null), signal);
  }

  const startFlight = () => {
    const existingFlight = inFlightRequests.get(cacheKey);
    if (existingFlight) {
      metrics.dedupHits += 1;
      return existingFlight;
    }

    metrics.networkRequests += 1;
    const flightPromise = Promise.resolve()
      .then(() => fetcher())
      .then((result) => {
        cooldownRegistry.delete(cacheKey);
        if (ttlMs > 0) {
          const ts = Date.now();
          const entry = {
            data: result,
            expiresAt: ts + ttlMs,
            staleUntil: ts + ttlMs + Math.max(0, staleTtlMs),
          };
          responseCache.set(cacheKey, entry);
          pruneMapIfNeeded(responseCache);
          if (persist) {
            writePersistedCache(cacheKey, entry);
          }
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
    return flightPromise;
  };

  const now = Date.now();
  if (!forceRefresh) {
    if (ttlMs > 0) {
      let cached = responseCache.get(cacheKey);
      if (!cached && persist) {
        cached = readPersistedCache(cacheKey);
        if (cached) {
          responseCache.set(cacheKey, cached);
        }
      }
      if (cached) {
        if (cached.expiresAt > now) {
          metrics.cacheHits += 1;
          return raceWithAbort(Promise.resolve(cached.data), signal);
        }
        if (staleTtlMs > 0 && cached.staleUntil && cached.staleUntil > now) {
          metrics.cacheHits += 1;
          if (!inFlightRequests.has(cacheKey)) {
            startFlight()
              .then((fresh) => {
                if (!signal?.aborted && typeof onRevalidate === "function") {
                  onRevalidate(fresh);
                }
              })
              .catch(() => {});
          }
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

  return raceWithAbort(startFlight(), signal);
}

export function invalidateCache(prefix = "") {
  if (!prefix) {
    responseCache.clear();
    cooldownRegistry.clear();
    mediaSummaryCache.clear();
    clearPersistedCache("");
    return;
  }
  for (const k of responseCache.keys()) {
    if (k.startsWith(prefix)) responseCache.delete(k);
  }
  for (const k of cooldownRegistry.keys()) {
    if (k.startsWith(prefix)) cooldownRegistry.delete(k);
  }
  clearPersistedCache(prefix);
}
