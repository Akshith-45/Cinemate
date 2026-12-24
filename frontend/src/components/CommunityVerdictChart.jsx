const DEFAULT_CATEGORIES = [
  { verdict_id: "masterpiece", label: "Masterpiece", emoji: "🏆", color: "#eab308", count: 0, percentage: 0 },
  { verdict_id: "worth_it", label: "Worth Watching", emoji: "🍿", color: "#10b981", count: 0, percentage: 0 },
  { verdict_id: "one_time_watch", label: "One-Time Watch", emoji: "👍", color: "#3b82f6", count: 0, percentage: 0 },
  { verdict_id: "skip", label: "Skip", emoji: "⏭️", color: "#ef4444", count: 0, percentage: 0 },
];

export default function CommunityVerdictChart({
  summary = null,
  isAuthenticated = false,
  isUpcoming = false,
  busy = false,
  onVote,
}) {
  const categories =
    Array.isArray(summary?.categories) && summary.categories.length === 4
      ? summary.categories
      : DEFAULT_CATEGORIES;
  const totalVotes = Number(summary?.total_votes || 0);
  const leadingPct = totalVotes > 0 ? Number(summary?.leading_percentage || 0) : 0;
  const leadingColor = summary?.leading_verdict?.color || "#e2e8f0";
  const userVerdictId = summary?.user_verdict_id || null;

  const radius = 66;
  const circumference = 2 * Math.PI * radius;

  let cumulativeFraction = 0;
  const segments =
    totalVotes > 0
      ? categories
          .filter((cat) => Number(cat.count || 0) > 0)
          .map((cat) => {
            const fraction = Number(cat.count || 0) / totalVotes;
            const dashLength = fraction * circumference;
            const dashOffset = -cumulativeFraction * circumference;
            cumulativeFraction += fraction;
            return {
              ...cat,
              dashArray: `${dashLength} ${circumference}`,
              dashOffset,
            };
          })
      : [];

  return (
    <div className="cm-verdict-section stack-sm" data-testid="community-verdict-section">
      <div className="section-header">
        <div>
          <h2 style={{ margin: 0 }}>Community Verdict</h2>
          {isUpcoming && (
            <small className="muted">Verdict voting unlocks after release.</small>
          )}
        </div>
      </div>

      <div className="cm-verdict-layout">
        <div className="cm-verdict-donut-wrap">
          <svg
            viewBox="0 0 180 180"
            className="cm-verdict-donut"
            role="img"
            aria-label={`Community Verdict donut chart: ${leadingPct}% leading across ${totalVotes} votes`}
          >
            <circle
              cx="90"
              cy="90"
              r={radius}
              fill="none"
              stroke="rgba(148, 163, 184, 0.16)"
              strokeWidth="16"
            />
            {segments.map((seg) => (
              <circle
                key={seg.verdict_id}
                cx="90"
                cy="90"
                r={radius}
                fill="none"
                stroke={seg.color}
                strokeWidth="16"
                strokeDasharray={seg.dashArray}
                strokeDashoffset={seg.dashOffset}
                strokeLinecap="butt"
                transform="rotate(-90 90 90)"
                data-testid={`verdict-segment-${seg.verdict_id}`}
              />
            ))}
          </svg>

          <div className="cm-verdict-center">
            <strong
              className="cm-verdict-center-pct"
              style={{ color: totalVotes > 0 ? leadingColor : "#94a3b8" }}
              data-testid="verdict-leading-percentage"
            >
              {leadingPct}%
            </strong>
            <span className="cm-verdict-center-votes" data-testid="verdict-total-votes">
              {totalVotes} {totalVotes === 1 ? "Vote" : "Votes"}
            </span>
          </div>
        </div>

        <div className="cm-verdict-legend" role="group" aria-label="Community Verdict categories">
          {categories.map((cat) => {
            const selected = userVerdictId === cat.verdict_id;
            const canVote = isAuthenticated && !isUpcoming && typeof onVote === "function";
            return (
              <button
                key={cat.verdict_id}
                type="button"
                className={`cm-verdict-item ${selected ? "is-selected" : ""}`}
                style={{ "--verdict-color": cat.color }}
                disabled={!canVote || busy}
                aria-pressed={canVote ? selected : undefined}
                onClick={() => canVote && onVote(cat.verdict_id, selected)}
              >
                <span className="cm-verdict-item-left">
                  <span
                    className="cm-verdict-dot"
                    style={{ backgroundColor: cat.color }}
                    aria-hidden="true"
                  />
                  {cat.emoji && (
                    <span className="cm-verdict-emoji" aria-hidden="true">
                      {cat.emoji}
                    </span>
                  )}
                  <span className="cm-verdict-label">{cat.label}</span>
                </span>
                <span className="cm-verdict-pct">{Number(cat.percentage || 0)}%</span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}
