/**
 * Normalize a login/reset identifier by stripping a single leading '@'
 * for username handles (e.g. '@alice' -> 'alice') while leaving emails
 * and multi-'@' strings untouched.
 */
export function normalizeLoginIdentifier(rawIdentifier) {
  const trimmed = String(rawIdentifier ?? "").trim();
  if (trimmed.startsWith("@")) {
    const candidate = trimmed.slice(1);
    if (candidate && !candidate.includes("@")) {
      return candidate;
    }
  }
  return trimmed;
}
