import { apiRequest } from "./client";

const unwrap = (res) => res?.data ?? res;

export function fetchMyGist(options = {}) {
  return apiRequest("/gist", { signal: options.signal }).then(unwrap);
}

export function regenerateMyGist() {
  return apiRequest("/gist/regenerate", { method: "POST" }).then(unwrap);
}

export function fetchUserProfileGist(userId, options = {}) {
  return apiRequest(`/users/${encodeURIComponent(userId)}/profile-gist`, {
    signal: options.signal,
  }).then(unwrap);
}
