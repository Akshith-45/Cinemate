import { apiRequest } from "./client";

export function fetchBackendHealth() {
  return apiRequest("/health");
}

export function fetchDatabaseHealth() {
  return apiRequest("/health/database");
}

export function fetchConfigHealth() {
  return apiRequest("/health/config");
}
