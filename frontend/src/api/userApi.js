import { apiRequest } from "./client";

export function fetchOwnProfile() {
  return apiRequest("/users/profile");
}

export function fetchUserProfileById(userId) {
  return apiRequest(`/users/${encodeURIComponent(userId)}`);
}

export function updateOwnProfile(payload) {
  return apiRequest("/users/profile", {
    method: "PUT",
    body: payload,
  });
}

export function updateUsername(username) {
  return apiRequest("/users/username", {
    method: "PATCH",
    body: { username },
  });
}

export function checkUsernameAvailability(username) {
  return apiRequest(`/users/username-available?username=${encodeURIComponent(username)}`);
}

export function updatePrivacySettings(payload) {
  return apiRequest("/users/privacy", {
    method: "PATCH",
    body: payload,
  });
}

export function uploadProfilePicture(file) {
  const formData = new FormData();
  formData.append("image", file);
  return apiRequest("/users/profile-picture", {
    method: "POST",
    body: formData,
  });
}

export function deleteProfilePicture() {
  return apiRequest("/users/profile-picture", {
    method: "DELETE",
  });
}
