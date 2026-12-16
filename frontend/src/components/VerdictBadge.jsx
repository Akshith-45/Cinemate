const HEX_COLOR_RE = /^#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?$/;

function safeBadgeColor(rawColor) {
  if (typeof rawColor !== "string") return null;
  const trimmed = rawColor.trim();
  return HEX_COLOR_RE.test(trimmed) ? trimmed : null;
}

/**
 * Render a backend-configured verdict badge without hardcoding verdict names, emojis, or colours.
 * Shows a neutral fallback badge when verdict metadata is unavailable.
 */
export default function VerdictBadge({ verdict, verdictId }) {
  if (!verdict || typeof verdict !== "object" || !verdict.name) {
    return (
      <span
        className="verdict-badge verdict-badge-fallback"
        title={verdictId ? "Verdict metadata unavailable" : "No verdict selected"}
      >
        {verdictId ? "Verdict unavailable" : "Reviewed"}
      </span>
    );
  }

  const color = safeBadgeColor(verdict.badge_color);
  const style = color
    ? {
        borderColor: `${color}66`,
        backgroundColor: `${color}1f`,
        color,
      }
    : undefined;

  return (
    <span
      className="verdict-badge"
      style={style}
      title={verdict.description || verdict.name}
    >
      {verdict.emoji && <span aria-hidden="true">{verdict.emoji}</span>}
      <span>{verdict.name}</span>
    </span>
  );
}
