import { apiRequest } from "./client";

const unwrap = (res) => res?.data ?? res;

export function fetchNotifications({ page = 1, limit = 20 } = {}, options = {}) {
  const params = new URLSearchParams({ page: String(page), limit: String(limit) });
  return apiRequest(`/notifications?${params.toString()}`, { signal: options.signal }).then(unwrap);
}

export function fetchUnreadNotificationCount(options = {}) {
  return apiRequest("/notifications/unread-count", { signal: options.signal }).then(unwrap);
}

export function markNotificationRead(notificationId) {
  return apiRequest(`/notifications/${encodeURIComponent(notificationId)}/read`, {
    method: "PATCH",
  }).then(unwrap);
}

export function markAllNotificationsRead() {
  return apiRequest("/notifications/read-all", {
    method: "POST",
  }).then(unwrap);
}
