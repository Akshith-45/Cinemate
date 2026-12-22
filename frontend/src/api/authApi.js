import { apiRequest, setCsrfToken } from "./client";

export function initGoogleOAuth() {
  return apiRequest("/auth/google/init");
}

export function loginWithGoogle(payload) {
  return apiRequest("/auth/google", {
    method: "POST",
    body: payload,
  });
}

export function registerWithPassword(payload) {
  return apiRequest("/auth/register", {
    method: "POST",
    body: payload,
  });
}

export function loginWithPassword(payload) {
  return apiRequest("/auth/login", {
    method: "POST",
    body: payload,
    timeoutMs: 25000,
  });
}

export function loginAdminWithPassword(payload) {
  return apiRequest("/auth/admin/login", {
    method: "POST",
    body: payload,
    timeoutMs: 25000,
  });
}

export function requestPasswordReset(identifier) {
  return apiRequest("/auth/password-reset/request", {
    method: "POST",
    body: { identifier },
  });
}

export function confirmPasswordReset(token, newPassword) {
  return apiRequest("/auth/password-reset/confirm", {
    method: "POST",
    body: { token, new_password: newPassword },
  });
}

export function fetchCurrentUser() {
  return apiRequest("/auth/me", { dedupe: true, cacheTtlMs: 0 });
}

export function refreshSession() {
  return apiRequest("/auth/refresh", {
    method: "POST",
  });
}

export async function logout() {
  const result = await apiRequest("/auth/logout", {
    method: "POST",
  });
  setCsrfToken("");
  return result;
}
