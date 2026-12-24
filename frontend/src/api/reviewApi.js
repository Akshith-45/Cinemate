import { apiRequest } from "./client";

function buildQuery(params = {}) {
  const search = new URLSearchParams();
  for (const [key, val] of Object.entries(params)) {
    if (val === undefined || val === null) continue;
    const str = String(val).trim();
    if (!str) continue;
    search.set(key, str);
  }
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

export function fetchActiveVerdicts(options = {}) {
  return apiRequest("/verdicts", {
    dedupe: true,
    cacheTtlMs: 300000,
    ...options,
  });
}

export function fetchUserReviews(
  userId,
  { media_type, search, page = 1, limit = 12 } = {},
  options = {}
) {
  const qs = buildQuery({ media_type, search, page, limit });
  return apiRequest(`/users/${encodeURIComponent(userId)}/reviews${qs}`, options);
}

export function fetchMediaReviews(
  tmdbId,
  { media_type = "movie", page, skip, limit = 10 } = {},
  options = {}
) {
  const queryParams =
    skip !== undefined && skip !== null
      ? { media_type, skip, limit }
      : { media_type, page: page ?? 1, limit };
  const qs = buildQuery(queryParams);
  return apiRequest(`/movies/${encodeURIComponent(tmdbId)}/reviews${qs}`, {
    dedupe: true,
    cacheTtlMs: 30000,
    ...options,
  });
}

export function createReview(
  tmdbId,
  { media_type = "movie", title = "", body, contains_spoilers = false, verdict_id = null } = {}
) {
  return apiRequest(`/movies/${encodeURIComponent(tmdbId)}/reviews`, {
    method: "POST",
    body: {
      media_type,
      title,
      body,
      contains_spoilers,
      ...(verdict_id ? { verdict_id } : {}),
    },
  });
}

export function updateReview(reviewId, payload) {
  return apiRequest(`/reviews/${encodeURIComponent(reviewId)}`, {
    method: "PUT",
    body: payload,
  });
}

export function deleteReview(reviewId) {
  return apiRequest(`/reviews/${encodeURIComponent(reviewId)}`, {
    method: "DELETE",
  });
}

export function likeReview(reviewId) {
  return apiRequest(`/reviews/${encodeURIComponent(reviewId)}/like`, {
    method: "POST",
  });
}

export function unlikeReview(reviewId) {
  return apiRequest(`/reviews/${encodeURIComponent(reviewId)}/like`, {
    method: "DELETE",
  });
}

export function fetchReviewComments(reviewId, { page = 1, limit = 20 } = {}, options = {}) {
  const qs = buildQuery({ page, limit });
  return apiRequest(`/reviews/${encodeURIComponent(reviewId)}/comments${qs}`, options);
}

export function createReviewComment(reviewId, { body, parent_comment_id = null } = {}) {
  return apiRequest(`/reviews/${encodeURIComponent(reviewId)}/comments`, {
    method: "POST",
    body: {
      body,
      ...(parent_comment_id ? { parent_comment_id } : {}),
    },
  });
}

export function deleteReviewComment(commentId) {
  return apiRequest(`/review-comments/${encodeURIComponent(commentId)}`, {
    method: "DELETE",
  });
}

export function likeReviewComment(commentId) {
  return apiRequest(`/review-comments/${encodeURIComponent(commentId)}/like`, {
    method: "POST",
  });
}

export function unlikeReviewComment(commentId) {
  return apiRequest(`/review-comments/${encodeURIComponent(commentId)}/like`, {
    method: "DELETE",
  });
}


export function fetchMediaVerdictSummary(tmdbId, { media_type = "movie" } = {}, options = {}) {
  const qs = buildQuery({ media_type });
  return apiRequest(`/movies/${encodeURIComponent(tmdbId)}/verdict-summary${qs}`, options);
}

export function submitMediaVerdict(tmdbId, { media_type = "movie", verdict_id } = {}) {
  return apiRequest(`/movies/${encodeURIComponent(tmdbId)}/verdict`, {
    method: "PUT",
    body: { media_type, verdict_id },
  });
}

export function removeMediaVerdict(tmdbId, { media_type = "movie" } = {}) {
  return apiRequest(`/movies/${encodeURIComponent(tmdbId)}/verdict`, {
    method: "DELETE",
    body: { media_type },
  });
}
