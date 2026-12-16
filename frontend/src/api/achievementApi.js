import { apiRequest } from "./client";

const unwrap = (res) => res?.data ?? res;

export function fetchMyAchievements(options = {}) {
  return apiRequest("/achievements", { signal: options.signal }).then(unwrap);
}

export function reconcileMyAchievements() {
  return apiRequest("/achievements/reconcile", { method: "POST" }).then(unwrap);
}

export function fetchUserAchievements(userId, options = {}) {
  return apiRequest(`/users/${encodeURIComponent(userId)}/achievements`, {
    signal: options.signal,
  }).then(unwrap);
}

export function fetchMonthlyChallenges(options = {}) {
  return apiRequest("/challenges", { signal: options.signal }).then(unwrap);
}

export function joinMonthlyChallenge(challengeId) {
  return apiRequest(`/challenges/${encodeURIComponent(challengeId)}/join`, {
    method: "POST",
  }).then(unwrap);
}

export function fetchLeaderboard(
  { category = "achievement_points", scope = "all_time", page = 1, limit = 20 } = {},
  options = {}
) {
  const params = new URLSearchParams({
    category,
    scope,
    page: String(page),
    limit: String(limit),
  });
  return apiRequest(`/leaderboards?${params.toString()}`, { signal: options.signal }).then(unwrap);
}
