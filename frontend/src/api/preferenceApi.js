import { apiRequest, invalidateApiCache } from "./client";

export async function fetchPreferences(options = {}) {
  const payload = await apiRequest("/preferences", {
    method: "GET",
    ...options,
  });
  return payload.data?.preferences;
}

export async function savePreferences(preferencesPayload) {
  const payload = await apiRequest("/preferences", {
    method: "POST",
    body: preferencesPayload,
  });
  invalidateApiCache("/recommendations/");
  invalidateApiCache("/preferences");
  return payload.data?.preferences;
}

export async function updatePreferences(partialPayload) {
  const payload = await apiRequest("/preferences", {
    method: "PATCH",
    body: partialPayload,
  });
  invalidateApiCache("/recommendations/");
  invalidateApiCache("/preferences");
  return payload.data?.preferences;
}

export async function resetPreferences() {
  const payload = await apiRequest("/preferences/reset", {
    method: "POST",
  });
  invalidateApiCache("/recommendations/");
  invalidateApiCache("/preferences");
  return payload.data?.preferences;
}
