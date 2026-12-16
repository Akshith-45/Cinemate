import { apiRequest } from "./client";

const unwrap = (res) => res?.data ?? res;

export function fetchWrapped(
  { period = "year", year, month, startDate, endDate, refresh = false } = {},
  options = {}
) {
  const params = new URLSearchParams({ period });
  if (year !== undefined && year !== null && String(year).trim() !== "") {
    params.set("year", String(year));
  }
  if (month !== undefined && month !== null && String(month).trim() !== "") {
    params.set("month", String(month));
  }
  if (startDate) params.set("start_date", String(startDate));
  if (endDate) params.set("end_date", String(endDate));
  if (refresh) params.set("refresh", "true");
  return apiRequest(`/wrapped?${params.toString()}`, { signal: options.signal }).then(unwrap);
}
