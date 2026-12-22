import React from "react";
import { formatLongDate } from "../utils/dateFormat";

export function CalendarIcon({ className = "cm-date-pill-icon" }) {
  return (
    <svg
      className={className}
      width="12"
      height="12"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <rect x="3" y="4" width="18" height="18" rx="2" ry="2" />
      <line x1="16" y1="2" x2="16" y2="6" />
      <line x1="8" y1="2" x2="8" y2="6" />
      <line x1="3" y1="10" x2="21" y2="10" />
    </svg>
  );
}

export function DatePill({
  date,
  fallback = "TBA",
  variant = "card",
  className = "",
}) {
  const formatted = formatLongDate(date, fallback);
  if (!formatted) return null;

  const classes = [
    "cm-date-pill",
    variant === "spotlight" ? "cm-date-pill--spotlight" : "",
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <span className={classes}>
      <CalendarIcon />
      <span>{formatted}</span>
    </span>
  );
}

export default DatePill;
