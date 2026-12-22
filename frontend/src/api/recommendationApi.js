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

export async function fetchHomepageRecommendations(
  { mediaType = "all", sectionLimit = 8, forceRefresh = false } = {},
  options = {}
) {
  const query = buildQuery({
    media_type: mediaType,
    section_limit: sectionLimit,
  });
  const payload = await apiRequest(`/recommendations/homepage${query}`, {
    method: "GET",
    cacheTtlMs: 60_000,
    staleTtlMs: 5 * 60 * 1000,
    persist: true,
    forceRefresh,
    ...options,
  });
  return payload.data?.homepage || { sections: [], cold_start: true };
}

export async function fetchHiddenGems(
  { mediaType = "all", page = 1, limit = 8, forceRefresh = false } = {},
  options = {}
) {
  const query = buildQuery({
    media_type: mediaType,
    page,
    limit,
  });
  const payload = await apiRequest(`/recommendations/hidden-gems${query}`, {
    method: "GET",
    cacheTtlMs: 60_000,
    staleTtlMs: 5 * 60 * 1000,
    persist: true,
    forceRefresh,
    ...options,
  });
  return payload.data?.hidden_gems || { items: [], pagination: { page: 1, total: 0 } };
}

export async function submitRecommendationFeedback({
  tmdbId,
  mediaType = "movie",
  feedbackType,
  reason = "",
}) {
  const payload = await apiRequest("/recommendations/feedback", {
    method: "PUT",
    body: {
      tmdb_id: tmdbId,
      media_type: mediaType,
      feedback_type: feedbackType,
      ...(reason ? { reason } : {}),
    },
  });
  invalidateApiCache("/recommendations/");
  return payload.data?.feedback;
}

export async function removeRecommendationFeedback({ tmdbId, mediaType = "movie" }) {
  const payload = await apiRequest("/recommendations/feedback", {
    method: "DELETE",
    body: {
      tmdb_id: tmdbId,
      media_type: mediaType,
    },
  });
  invalidateApiCache("/recommendations/");
  return payload.data;
}
