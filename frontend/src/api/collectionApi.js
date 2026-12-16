import { apiRequest } from "./client";

const unwrap = (res) => res?.data ?? res;

export function fetchPublicCollections({ search = "", page = 1, limit = 12 } = {}, options = {}) {
  const params = new URLSearchParams();
  if (search && search.trim()) params.set("search", search.trim());
  params.set("page", String(page));
  params.set("limit", String(limit));
  return apiRequest(`/collections?${params.toString()}`, { signal: options.signal }).then(unwrap);
}

export function fetchMyCollections({ page = 1, limit = 20 } = {}, options = {}) {
  const params = new URLSearchParams({ page: String(page), limit: String(limit) });
  return apiRequest(`/collections/mine?${params.toString()}`, { signal: options.signal }).then(unwrap);
}

export function fetchUserCollections(userId, { page = 1, limit = 20 } = {}, options = {}) {
  const params = new URLSearchParams({ page: String(page), limit: String(limit) });
  return apiRequest(`/users/${encodeURIComponent(userId)}/collections?${params.toString()}`, {
    signal: options.signal,
  }).then(unwrap);
}

export function fetchCollectionDetail(collectionRef, options = {}) {
  return apiRequest(`/collections/${encodeURIComponent(collectionRef)}`, {
    signal: options.signal,
  }).then(unwrap);
}

export function createCollection(payload) {
  return apiRequest("/collections", {
    method: "POST",
    body: payload,
  }).then(unwrap);
}

export function updateCollection(collectionId, payload) {
  return apiRequest(`/collections/${encodeURIComponent(collectionId)}`, {
    method: "PUT",
    body: payload,
  }).then(unwrap);
}

export function deleteCollection(collectionId) {
  return apiRequest(`/collections/${encodeURIComponent(collectionId)}`, {
    method: "DELETE",
  }).then(unwrap);
}

export function addCollectionItem(collectionId, payload) {
  return apiRequest(`/collections/${encodeURIComponent(collectionId)}/items`, {
    method: "POST",
    body: payload,
  }).then(unwrap);
}

export function removeCollectionItem(collectionId, tmdbId, mediaType = "movie") {
  return apiRequest(
    `/collections/${encodeURIComponent(collectionId)}/items/${encodeURIComponent(mediaType)}/${encodeURIComponent(tmdbId)}`,
    { method: "DELETE" }
  ).then(unwrap);
}

export function reorderCollectionItems(collectionId, items) {
  return apiRequest(`/collections/${encodeURIComponent(collectionId)}/reorder`, {
    method: "PUT",
    body: { items },
  }).then(unwrap);
}
