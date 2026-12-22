import { apiRequest, invalidateApiCache } from "./client";

const unwrap = (res) => res?.data ?? res;

export function fetchMyGist(options = {}) {
  return apiRequest("/gist", {
    signal: options.signal,
    timeoutMs: options.timeoutMs ?? 60000,
    dedupe: true,
    cacheTtlMs: 30_000,
    staleTtlMs: 10 * 60 * 1000,
    persist: true,
    forceRefresh: Boolean(options.forceRefresh),
  }).then(unwrap);
}

export async function regenerateMyGist(options = {}) {
  const payload = {};
  if (options.humourLevel !== undefined && options.humourLevel !== null) {
    payload.humour_level = options.humourLevel;
  }
  if (options.language) {
    payload.language = options.language;
  }
  const res = await apiRequest("/gist/regenerate", {
    method: "POST",
    body: Object.keys(payload).length > 0 ? payload : undefined,
    signal: options.signal,
    timeoutMs: options.timeoutMs ?? 60000,
  }).then(unwrap);
  invalidateApiCache("GET:/gist");
  return res;
}

export function fetchUserProfileGist(userId, options = {}) {
  return apiRequest(`/users/${encodeURIComponent(userId)}/profile-gist`, {
    signal: options.signal,
  }).then(unwrap);
}
