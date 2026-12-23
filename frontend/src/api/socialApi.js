import { apiRequest } from "./client";

const unwrap = (res) => res?.data ?? res;

export function searchUsers({ query = "", page = 1, limit = 12 } = {}, options = {}) {
  const params = new URLSearchParams({
    page: String(page),
    limit: String(limit),
  });
  if (query && query.trim()) {
    params.set("q", query.trim());
  }
  return apiRequest(`/users/search?${params.toString()}`, { signal: options.signal }).then(unwrap);
}

export function fetchFriendSuggestions({ limit = 12 } = {}, options = {}) {
  const params = new URLSearchParams({ limit: String(limit) });
  return apiRequest(`/users/suggestions?${params.toString()}`, { signal: options.signal }).then(unwrap);
}

export function followUser(targetUserId) {
  return apiRequest(`/users/${encodeURIComponent(targetUserId)}/follow`, {
    method: "POST",
  }).then(unwrap);
}

export function unfollowUser(targetUserId) {
  return apiRequest(`/users/${encodeURIComponent(targetUserId)}/follow`, {
    method: "DELETE",
  }).then(unwrap);
}

export function cancelFollowRequest(targetUserId) {
  return apiRequest(`/users/${encodeURIComponent(targetUserId)}/follow-request`, {
    method: "DELETE",
  }).then(unwrap);
}

export function fetchIncomingFollowRequests({ page = 1, limit = 20 } = {}) {
  const qs = new URLSearchParams({
    page: String(page),
    limit: String(limit),
  });
  return apiRequest(`/users/follow-requests/incoming?${qs.toString()}`).then(unwrap);
}

export function acceptFollowRequest(requesterId) {
  return apiRequest(`/users/follow-requests/${encodeURIComponent(requesterId)}/accept`, {
    method: "POST",
  }).then(unwrap);
}

export function declineFollowRequest(requesterId) {
  return apiRequest(`/users/follow-requests/${encodeURIComponent(requesterId)}/decline`, {
    method: "POST",
  }).then(unwrap);
}

export function fetchUserFollowers(userId, { page = 1, limit = 20 } = {}, options = {}) {
  const params = new URLSearchParams({ page: String(page), limit: String(limit) });
  return apiRequest(`/users/${encodeURIComponent(userId)}/followers?${params.toString()}`, {
    signal: options.signal,
  }).then(unwrap);
}

export function fetchUserFollowing(userId, { page = 1, limit = 20 } = {}, options = {}) {
  const params = new URLSearchParams({ page: String(page), limit: String(limit) });
  return apiRequest(`/users/${encodeURIComponent(userId)}/following?${params.toString()}`, {
    signal: options.signal,
  }).then(unwrap);
}

export function fetchUserCompatibility(targetUserId, options = {}) {
  return apiRequest(`/users/${encodeURIComponent(targetUserId)}/compatibility`, {
    signal: options.signal,
  }).then(unwrap);
}

export function blockUser(targetUserId) {
  return apiRequest(`/users/${encodeURIComponent(targetUserId)}/block`, {
    method: "POST",
  }).then(unwrap);
}

export function unblockUser(targetUserId) {
  return apiRequest(`/users/${encodeURIComponent(targetUserId)}/block`, {
    method: "DELETE",
  }).then(unwrap);
}

export function fetchBlockedUsers(options = {}) {
  return apiRequest("/users/blocks", { signal: options.signal }).then(unwrap);
}
