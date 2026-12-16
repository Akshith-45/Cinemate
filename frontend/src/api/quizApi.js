import { apiRequest } from "./client";

const unwrap = (res) => res?.data ?? res;

export function fetchMyQuizRooms({ page = 1, limit = 20 } = {}, options = {}) {
  const params = new URLSearchParams({ page: String(page), limit: String(limit) });
  return apiRequest(`/quizzes?${params.toString()}`, { signal: options.signal }).then(unwrap);
}

export function createQuizRoom(payload) {
  return apiRequest("/quizzes", { method: "POST", body: payload }).then(unwrap);
}

export function joinQuizByCode(roomCode) {
  return apiRequest("/quizzes/join-by-code", {
    method: "POST",
    body: { room_code: roomCode },
  }).then(unwrap);
}

export function fetchQuizRoom(roomId, options = {}) {
  return apiRequest(`/quizzes/${encodeURIComponent(roomId)}`, {
    signal: options.signal,
  }).then(unwrap);
}

export function joinQuizRoom(roomId) {
  return apiRequest(`/quizzes/${encodeURIComponent(roomId)}/join`, {
    method: "POST",
  }).then(unwrap);
}

export function startQuizRoom(roomId) {
  return apiRequest(`/quizzes/${encodeURIComponent(roomId)}/start`, {
    method: "POST",
  }).then(unwrap);
}

export function submitQuizAnswer(roomId, { roundIndex, selectedIndex }) {
  return apiRequest(`/quizzes/${encodeURIComponent(roomId)}/answer`, {
    method: "POST",
    body: { round_index: roundIndex, selected_index: selectedIndex },
  }).then(unwrap);
}

export function advanceQuizRound(roomId) {
  return apiRequest(`/quizzes/${encodeURIComponent(roomId)}/next-round`, {
    method: "POST",
  }).then(unwrap);
}

export function cancelQuizRoom(roomId) {
  return apiRequest(`/quizzes/${encodeURIComponent(roomId)}/cancel`, {
    method: "POST",
  }).then(unwrap);
}

export function rematchQuizRoom(roomId) {
  return apiRequest(`/quizzes/${encodeURIComponent(roomId)}/rematch`, {
    method: "POST",
  }).then(unwrap);
}

export function fetchQuizHistory({ page = 1, limit = 20 } = {}, options = {}) {
  const params = new URLSearchParams({ page: String(page), limit: String(limit) });
  return apiRequest(`/quizzes/history?${params.toString()}`, { signal: options.signal }).then(unwrap);
}

export function fetchQuizLeaderboard({ limit = 20 } = {}, options = {}) {
  const params = new URLSearchParams({ limit: String(limit) });
  return apiRequest(`/quizzes/leaderboard?${params.toString()}`, { signal: options.signal }).then(unwrap);
}
