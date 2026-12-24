import { useState } from "react";

function getInitials(user, fallbackName = "R") {
  const raw = String(
    user?.display_name || user?.username || fallbackName || "R"
  ).trim();
  const parts = raw.replace(/^@/, "").split(/\s+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }
  return (parts[0]?.[0] || "R").toUpperCase();
}

export default function UserAvatar({
  user = null,
  src = "",
  name = "",
  className = "friend-avatar",
  fallbackClassName = "friend-avatar-fallback",
  alt = "",
}) {
  const [imgError, setImgError] = useState(false);
  const avatarUrl = String(src || user?.profile_picture_url || "").trim();
  const displayName =
    alt ||
    name ||
    user?.display_name ||
    (user?.username ? `@${user.username}` : "RAID User");
  const initials = getInitials(user, name || "R");

  if (avatarUrl && !imgError) {
    return (
      <img
        key={avatarUrl}
        src={avatarUrl}
        alt={displayName}
        className={className}
        loading="lazy"
        onError={() => setImgError(true)}
      />
    );
  }

  return (
    <span
      className={`${className} ${fallbackClassName}`}
      aria-hidden="true"
      data-testid="user-avatar-fallback"
    >
      {initials}
    </span>
  );
}
