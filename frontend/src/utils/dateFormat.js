const MONTHS_LONG = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];

function parseDateParts(rawValue) {
  if (!rawValue) return null;
  const str = String(rawValue).trim();
  if (!str) return null;

  // Match YYYY-MM-DD (or ISO timestamp starting with YYYY-MM-DD) without timezone shifts.
  const isoMatch = /^(\d{4})-(\d{2})-(\d{2})/.exec(str);
  if (isoMatch) {
    const year = Number(isoMatch[1]);
    const month = Number(isoMatch[2]);
    const day = Number(isoMatch[3]);
    if (month >= 1 && month <= 12 && day >= 1 && day <= 31) {
      return { year, month, day };
    }
  }

  // Fallback for full timestamp strings without leading ISO date.
  const parsed = new Date(str);
  if (!Number.isNaN(parsed.getTime())) {
    return {
      year: parsed.getUTCFullYear(),
      month: parsed.getUTCMonth() + 1,
      day: parsed.getUTCDate(),
    };
  }

  return null;
}

/**
 * Format a date as "DD Month YYYY" (e.g. "24 November 2026") for the Detail Hero Card.
 */
export function formatLongDate(rawValue, fallback = "Release date TBA") {
  const parts = parseDateParts(rawValue);
  if (!parts) {
    const trimmed = String(rawValue || "").trim();
    if (/^\d{4}$/.test(trimmed)) return trimmed;
    return fallback;
  }
  const day = String(parts.day).padStart(2, "0");
  const monthName = MONTHS_LONG[parts.month - 1];
  return `${day} ${monthName} ${parts.year}`;
}

/**
 * Format a date as "DD-MM-YYYY" (e.g. "24-11-2026") for all non-hero sections.
 */
export function formatNumericDate(rawValue, fallback = "TBA") {
  const parts = parseDateParts(rawValue);
  if (!parts) {
    const trimmed = String(rawValue || "").trim();
    if (/^\d{4}$/.test(trimmed)) return trimmed;
    return fallback;
  }
  const day = String(parts.day).padStart(2, "0");
  const month = String(parts.month).padStart(2, "0");
  return `${day}-${month}-${parts.year}`;
}

/**
 * Return true if rawValue represents a valid calendar date on or before today (UTC YYYY-MM-DD).
 * Missing or invalid dates return false safely.
 */
export function isDateReleased(rawValue) {
  const parts = parseDateParts(rawValue);
  if (!parts) return false;
  const isoDate = `${String(parts.year).padStart(4, "0")}-${String(parts.month).padStart(2, "0")}-${String(parts.day).padStart(2, "0")}`;
  const todayIso = new Date().toISOString().slice(0, 10);
  return isoDate <= todayIso;
}
