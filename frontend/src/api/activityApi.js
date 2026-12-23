import { apiRequest, invalidateApiCache } from "./client";

function buildQuery(params = {}) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  });
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

function invalidateActivityCaches() {
  invalidateApiCache("/activity/");
  invalidateApiCache("/recommendations/");
}

export async function fetchMediaActivity(tmdbId, mediaType = "movie", options = {}) {
  const query = buildQuery({ media_type: mediaType });
  const payload = await apiRequest(`/activity/movies/${tmdbId}${query}`, {
    method: "GET",
    ...options,
  });
  return payload.data?.activity;
}

export async function markMediaWatched(tmdbId, mediaType = "movie") {
  const payload = await apiRequest(`/activity/movies/${tmdbId}/watched`, {
    method: "PUT",
    body: { media_type: mediaType },
  });
  invalidateActivityCaches();
  return payload.data?.activity;
}

export async function removeMediaWatched(tmdbId, mediaType = "movie") {
  const payload = await apiRequest(`/activity/movies/${tmdbId}/watched`, {
    method: "DELETE",
    body: { media_type: mediaType },
  });
  invalidateActivityCaches();
  return payload.data?.activity;
}

export async function rewatchMedia(tmdbId, mediaType = "movie") {
  const payload = await apiRequest(`/activity/movies/${tmdbId}/rewatch`, {
    method: "POST",
    body: { media_type: mediaType },
  });
  invalidateActivityCaches();
  return payload.data?.activity;
}

export async function addToWatchlist(tmdbId, mediaType = "movie") {
  const payload = await apiRequest(`/activity/movies/${tmdbId}/watchlist`, {
    method: "PUT",
    body: { media_type: mediaType },
  });
  invalidateActivityCaches();
  return payload.data?.activity;
}

export async function removeFromWatchlist(tmdbId, mediaType = "movie") {
  const payload = await apiRequest(`/activity/movies/${tmdbId}/watchlist`, {
    method: "DELETE",
    body: { media_type: mediaType },
  });
  invalidateActivityCaches();
  return payload.data?.activity;
}

export async function likeMedia(tmdbId, mediaType = "movie") {
  const payload = await apiRequest(`/activity/movies/${tmdbId}/like`, {
    method: "PUT",
    body: { media_type: mediaType },
  });
  invalidateActivityCaches();
  return payload.data?.activity;
}

export async function unlikeMedia(tmdbId, mediaType = "movie") {
  const payload = await apiRequest(`/activity/movies/${tmdbId}/like`, {
    method: "DELETE",
    body: { media_type: mediaType },
  });
  invalidateActivityCaches();
  return payload.data?.activity;
}

export async function rateMedia(tmdbId, mediaType = "movie", rating) {
  const payload = await apiRequest(`/activity/movies/${tmdbId}/rating`, {
    method: "PUT",
    body: { media_type: mediaType, rating },
  });
  invalidateActivityCaches();
  return payload.data?.activity;
}

export async function removeMediaRating(tmdbId, mediaType = "movie") {
  const payload = await apiRequest(`/activity/movies/${tmdbId}/rating`, {
    method: "DELETE",
    body: { media_type: mediaType },
  });
  invalidateActivityCaches();
  return payload.data?.activity;
}

export async function fetchWatchHistory({ mediaType, page = 1, limit = 12 } = {}, options = {}) {
  const query = buildQuery({ media_type: mediaType, page, limit });
  const payload = await apiRequest(`/activity/history${query}`, {
    method: "GET",
    ...options,
  });
  return payload.data;
}

export async function fetchWatchlist({ mediaType, page = 1, limit = 12 } = {}, options = {}) {
  const query = buildQuery({ media_type: mediaType, page, limit });
  const payload = await apiRequest(`/activity/watchlist${query}`, {
    method: "GET",
    ...options,
  });
  return payload.data;
}

export async function fetchUserProfileActivity(
  userId,
  { category = "watched", mediaType, search, page = 1, limit = 12 } = {},
  options = {}
) {
  const query = buildQuery({
    category,
    media_type: mediaType && mediaType !== "all" ? mediaType : undefined,
    search: search || undefined,
    page,
    limit,
  });
  const payload = await apiRequest(`/activity/users/${userId}${query}`, {
    method: "GET",
    ...options,
  });
  return payload.data;
}

export async function fetchTvShowProgress(tmdbId, options = {}) {
  const payload = await apiRequest(`/activity/tv/${tmdbId}/progress`, {
    method: "GET",
    ...options,
  });
  return payload.data?.progress;
}

export async function markTvEpisodeWatched(tmdbId, seasonNumber, episodeNumber, { rewatch = false } = {}) {
  const payload = await apiRequest(
    `/activity/tv/${tmdbId}/seasons/${seasonNumber}/episodes/${episodeNumber}/watched`,
    {
      method: "PUT",
      body: rewatch ? { rewatch: true } : undefined,
    }
  );
  invalidateActivityCaches();
  return payload.data;
}

export async function unmarkTvEpisodeWatched(tmdbId, seasonNumber, episodeNumber) {
  const payload = await apiRequest(
    `/activity/tv/${tmdbId}/seasons/${seasonNumber}/episodes/${episodeNumber}/watched`,
    {
      method: "DELETE",
    }
  );
  invalidateActivityCaches();
  return payload.data;
}

export async function fetchContinueWatching({ limit = 12 } = {}, options = {}) {
  const query = buildQuery({ limit });
  const payload = await apiRequest(`/activity/tv/continue-watching${query}`, {
    method: "GET",
    ...options,
  });
  return payload.data;
}
