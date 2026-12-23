import { apiRequest } from "./client";

const unwrap = (res) => res?.data ?? res;

export function fetchAdminOverview(options = {}) {
  return apiRequest("/admin/overview", { signal: options.signal }).then(unwrap);
}

export function fetchAdminUsers({ search = "", status = "", page = 1, limit = 20 } = {}, options = {}) {
  const params = new URLSearchParams({ page: String(page), limit: String(limit) });
  if (search) params.set("search", search);
  if (status) params.set("status", status);
  return apiRequest(`/admin/users?${params.toString()}`, { signal: options.signal }).then(unwrap);
}

export function fetchAdminUserDetail(userId, options = {}) {
  return apiRequest(`/admin/users/${encodeURIComponent(userId)}`, { signal: options.signal }).then(unwrap);
}

export function suspendAdminUser(userId, { reason }) {
  return apiRequest(`/admin/users/${encodeURIComponent(userId)}/suspend`, {
    method: "POST",
    body: { reason, confirm: true },
  }).then(unwrap);
}

export function restoreAdminUser(userId, { reason = "" } = {}) {
  return apiRequest(`/admin/users/${encodeURIComponent(userId)}/restore`, {
    method: "POST",
    body: { reason, confirm: true },
  }).then(unwrap);
}

export function updateAdminUserRole(userId, { role, reason = "" }) {
  return apiRequest(`/admin/users/${encodeURIComponent(userId)}/role`, {
    method: "POST",
    body: { role, reason, confirm: true },
  }).then(unwrap);
}

export function inspectAdminCatalogItem({ tmdb_id, media_type = "movie" }, options = {}) {
  const params = new URLSearchParams({
    tmdb_id: String(tmdb_id),
    media_type,
  });
  return apiRequest(`/admin/catalog/inspect?${params.toString()}`, {
    signal: options.signal,
    cacheTtlMs: 0,
    timeoutMs: 20000,
  }).then(unwrap);
}

export function fetchAdminFeaturedCatalog(options = {}) {
  return apiRequest("/admin/catalog/featured", { signal: options.signal }).then(unwrap);
}

export function updateAdminFeaturedCatalog(payload) {
  return apiRequest("/admin/catalog/featured", {
    method: "PUT",
    body: payload,
  }).then(unwrap);
}

export function fetchAdminQuizzes({ status = "", page = 1, limit = 20 } = {}, options = {}) {
  const params = new URLSearchParams({ page: String(page), limit: String(limit) });
  if (status) params.set("status", status);
  return apiRequest(`/admin/quizzes?${params.toString()}`, { signal: options.signal }).then(unwrap);
}

export function fetchModerationReports({ status = "open", page = 1, limit = 25 } = {}, options = {}) {
  const params = new URLSearchParams({ page: String(page), limit: String(limit) });
  if (status) params.set("status", status);
  return apiRequest(`/admin/moderation/reports?${params.toString()}`, { signal: options.signal }).then(unwrap);
}

export function resolveModerationReport(reportId, { action, reason = "" }) {
  return apiRequest(`/admin/moderation/reports/${encodeURIComponent(reportId)}/resolve`, {
    method: "POST",
    body: { action, reason },
  }).then(unwrap);
}

export function fetchPendingQuizQuestions({ limit = 50 } = {}, options = {}) {
  return apiRequest(`/quizzes/questions/pending?limit=${encodeURIComponent(limit)}`, {
    signal: options.signal,
  }).then(unwrap);
}

export function reviewQuizQuestion(questionId, { action, reason = "" }) {
  return apiRequest(`/quizzes/questions/${encodeURIComponent(questionId)}/review`, {
    method: "POST",
    body: { action, reason },
  }).then(unwrap);
}

export function fetchAdminAiStatus(options = {}) {
  return apiRequest("/admin/ai", { signal: options.signal }).then(unwrap);
}

export function updateAdminAiConfig({ primary_provider, fallback_provider }) {
  return apiRequest("/admin/ai/config", {
    method: "PATCH",
    body: { primary_provider, fallback_provider },
  }).then(unwrap);
}

export function runAdminAiHealthCheck() {
  return apiRequest("/admin/ai/health-check", { method: "POST" }).then(unwrap);
}

export function triggerAdminQuizBatch({ tmdb_id, title, count = 3 }) {
  return apiRequest("/admin/ai/quiz-batch", {
    method: "POST",
    body: { tmdb_id: Number(tmdb_id), title, count: Number(count) },
  }).then(unwrap);
}

export function fetchAdminSettings(options = {}) {
  return apiRequest("/admin/settings", { signal: options.signal }).then(unwrap);
}

export function updateAdminSettings(payload) {
  return apiRequest("/admin/settings", { method: "PATCH", body: payload }).then(unwrap);
}

export function uploadAdminOpeningSound(file) {
  const formData = new FormData();
  formData.append("file", file);
  return apiRequest("/admin/settings/opening-sound/upload", {
    method: "POST",
    body: formData,
    timeoutMs: 20000,
  }).then(unwrap);
}

export function deleteAdminOpeningSoundCustom(restorePreset = "cinematic_chime") {
  const qs = restorePreset ? `?preset=${encodeURIComponent(restorePreset)}` : "";
  return apiRequest(`/admin/settings/opening-sound/custom${qs}`, {
    method: "DELETE",
    timeoutMs: 20000,
  }).then(unwrap);
}

export function fetchAdminAuditLogs({ action = "", page = 1, limit = 25 } = {}, options = {}) {
  const params = new URLSearchParams({ page: String(page), limit: String(limit) });
  if (action) params.set("action", action);
  return apiRequest(`/admin/audit-logs?${params.toString()}`, { signal: options.signal }).then(unwrap);
}

export function fetchAdminIntegrations(options = {}) {
  return apiRequest("/admin/integrations", { signal: options.signal, cacheTtlMs: 0 }).then(unwrap);
}

export function validateAndUpdateIntegrationKey(provider, apiKey) {
  return apiRequest(`/admin/integrations/${encodeURIComponent(provider)}/validate-update`, {
    method: "POST",
    body: { api_key: apiKey },
    timeoutMs: 20000,
  }).then(unwrap);
}

export function testAdminIntegrationConnection(provider) {
  return apiRequest(`/admin/integrations/${encodeURIComponent(provider)}/test`, {
    method: "POST",
    timeoutMs: 20000,
  }).then(unwrap);
}

export function rollbackAdminIntegrationKey(provider) {
  return apiRequest(`/admin/integrations/${encodeURIComponent(provider)}/rollback`, {
    method: "POST",
    timeoutMs: 20000,
  }).then(unwrap);
}
