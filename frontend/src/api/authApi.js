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
