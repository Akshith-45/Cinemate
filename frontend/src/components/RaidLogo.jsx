export default function RaidLogo({ size = 28, showWordmark = true, label = "RAID" }) {
  return (
    <span
      className="raid-brand-lockup"
      style={{ display: "inline-flex", alignItems: "center", gap: "0.5rem" }}
    >
      <svg
        xmlns="http://www.w3.org/2000/svg"
        width={size}
        height={size}
        viewBox="0 0 64 64"
        fill="none"
        aria-hidden="true"
      >
        <rect width="64" height="64" rx="16" fill="#071C27" />
        <rect
          x="3"
          y="3"
          width="58"
          height="58"
          rx="13"
          stroke="#38BDF8"
          strokeOpacity="0.4"
          strokeWidth="2"
        />
        <path
          d="M19 46V18H34.5C41.4 18 45.5 21.6 45.5 27.2C45.5 31.6 43 34.8 38.6 36.1L46.5 46H37.8L30.8 36.8H26.4V46H19ZM26.4 30.8H33.8C36.6 30.8 38.1 29.5 38.1 27.3C38.1 25.1 36.6 23.9 33.8 23.9H26.4V30.8Z"
          fill="#DCE9E8"
        />
        <circle cx="48" cy="18" r="4.5" fill="#38BDF8" />
      </svg>
      {showWordmark && <span className="cm-brand-name">{label}</span>}
    </span>
  );
}
