import { apiRequest } from "./client";

const unwrap = (res) => res?.data ?? res;

export function fetchJoinedCommunities(options = {}) {
  return apiRequest("/communities/joined", { signal: options.signal }).then(unwrap);
}

export function discoverCommunities({ query = "", page = 1, limit = 20 } = {}, options = {}) {
  const params = new URLSearchParams({ page: String(page), limit: String(limit) });
  if (query && query.trim()) params.set("q", query.trim());
  return apiRequest(`/communities/discover?${params.toString()}`, { signal: options.signal }).then(unwrap);
}

export function createCommunity({ name, description = "", icon = "", visibility = "public" }) {
  return apiRequest("/communities", {
    method: "POST",
    body: { name, description, icon, visibility },
  }).then(unwrap);
}

export function fetchCommunityDetails(communityId, options = {}) {
  return apiRequest(`/communities/${encodeURIComponent(communityId)}`, {
    signal: options.signal,
  }).then(unwrap);
}

export function updateCommunity(communityId, updates) {
  return apiRequest(`/communities/${encodeURIComponent(communityId)}`, {
    method: "PATCH",
    body: updates,
  }).then(unwrap);
}

export function deleteCommunity(communityId) {
  return apiRequest(`/communities/${encodeURIComponent(communityId)}`, {
    method: "DELETE",
  }).then(unwrap);
}

export function joinCommunity(communityId) {
  return apiRequest(`/communities/${encodeURIComponent(communityId)}/join`, {
    method: "POST",
  }).then(unwrap);
}

export function leaveCommunity(communityId) {
  return apiRequest(`/communities/${encodeURIComponent(communityId)}/leave`, {
    method: "POST",
  }).then(unwrap);
}

export function requestCommunityMembership(communityId) {
  return apiRequest(`/communities/${encodeURIComponent(communityId)}/requests`, {
    method: "POST",
  }).then(unwrap);
}

export function fetchCommunityRequests(communityId, options = {}) {
  return apiRequest(`/communities/${encodeURIComponent(communityId)}/requests`, {
    signal: options.signal,
  }).then(unwrap);
}

export function reviewCommunityRequest(communityId, requestId, action) {
  return apiRequest(
    `/communities/${encodeURIComponent(communityId)}/requests/${encodeURIComponent(requestId)}`,
    {
      method: "POST",
      body: { action },
    }
  ).then(unwrap);
}

export function fetchCommunityMembers(communityId, options = {}) {
  return apiRequest(`/communities/${encodeURIComponent(communityId)}/members`, {
    signal: options.signal,
  }).then(unwrap);
}

export function updateCommunityMemberRole(communityId, targetUserId, role) {
  return apiRequest(
    `/communities/${encodeURIComponent(communityId)}/members/${encodeURIComponent(targetUserId)}`,
    {
      method: "PATCH",
      body: { role },
    }
  ).then(unwrap);
}

export function removeCommunityMember(communityId, targetUserId) {
  return apiRequest(
    `/communities/${encodeURIComponent(communityId)}/members/${encodeURIComponent(targetUserId)}`,
    { method: "DELETE" }
  ).then(unwrap);
}

export function createCommunityChannel(communityId, { name, description = "" }) {
  return apiRequest(`/communities/${encodeURIComponent(communityId)}/channels`, {
    method: "POST",
    body: { name, description },
  }).then(unwrap);
}

export function updateCommunityChannel(communityId, channelId, updates) {
  return apiRequest(
    `/communities/${encodeURIComponent(communityId)}/channels/${encodeURIComponent(channelId)}`,
    {
      method: "PATCH",
      body: updates,
    }
  ).then(unwrap);
}

export function deleteCommunityChannel(communityId, channelId) {
  return apiRequest(
    `/communities/${encodeURIComponent(communityId)}/channels/${encodeURIComponent(channelId)}`,
    { method: "DELETE" }
  ).then(unwrap);
}
