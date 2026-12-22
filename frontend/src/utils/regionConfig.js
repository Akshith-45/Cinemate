/** Centralized frontend region/country configuration (Stage 5). */

export const DEFAULT_COUNTRY = "IN";

export const COMMON_REGIONS = ["IN", "US", "GB", "CA", "AU", "FR", "DE", "JP"];

export const COUNTRY_OPTIONS = [
  { code: "IN", label: "India (IN)" },
  { code: "US", label: "United States (US)" },
  { code: "GB", label: "United Kingdom (GB)" },
  { code: "CA", label: "Canada (CA)" },
  { code: "AU", label: "Australia (AU)" },
  { code: "FR", label: "France (FR)" },
  { code: "DE", label: "Germany (DE)" },
  { code: "JP", label: "Japan (JP)" },
];

export function resolvePreferredCountry(user) {
  const raw = String(user?.preferred_country || "").trim().toUpperCase();
  return /^[A-Z]{2}$/.test(raw) ? raw : DEFAULT_COUNTRY;
}
