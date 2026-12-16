import { apiRequest } from "./client";

const unwrap = (res) => res?.data ?? res;

export function fetchSocialFeed({ page = 1, limit = 20 } = {}, options = {}) {
  const params = new URLSearchParams({ page: String(page), limit: String(limit) });
  return apiRequest(`/feed?${params.toString()}`, { signal: options.signal }).then(unwrap);
}
