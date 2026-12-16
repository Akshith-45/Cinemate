import { useState } from "react";

export default function ShareableWrappedCard({ wrapped, user }) {
  const [showHandle, setShowHandle] = useState(true);
  const [showStats, setShowStats] = useState(true);
  const [showPersonality, setShowPersonality] = useState(true);
  const [statusMsg, setStatusMsg] = useState("");

  const stats = wrapped?.viewing_stats || {};
  const prefs = wrapped?.preferences || {};
  const personality = wrapped?.personality || {};
  const periodLabel = wrapped?.period?.label || "CineMate Wrapped";
  const topGenre = prefs.top_genres?.[0]?.name || "Eclectic";
  const topDirector = prefs.favourite_directors?.[0]?.name || "";
  const handle = user?.username ? `@${user.username}` : user?.display_name || "CineMate Member";

  function buildShareText() {
    const lines = [
      `My ${periodLabel} on CineMate`,
      showStats
        ? `${stats.unique_movies_watched ?? 0} Movies · ${stats.unique_tv_watched ?? 0} TV Shows · ${stats.total_rewatches ?? 0} Rewatches · Top Genre: ${topGenre}`
        : "",
      showPersonality && personality.title ? `Personality: "${personality.title}"` : "",
      showHandle ? `— ${handle}` : "— CineMate",
      window.location.origin,
    ].filter(Boolean);
    return lines.join("\n");
  }

  function renderCanvasPng() {
    const canvas = document.createElement("canvas");
    canvas.width = 960;
    canvas.height = 540;
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;

    const grad = ctx.createLinearGradient(0, 0, 960, 540);
    grad.addColorStop(0, "#090d16");
    grad.addColorStop(0.55, "#1e1b4b");
    grad.addColorStop(1, "#0f172a");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, 960, 540);

    ctx.strokeStyle = "rgba(96, 165, 250, 0.45)";
    ctx.lineWidth = 4;
    ctx.strokeRect(20, 20, 920, 500);

    ctx.fillStyle = "#60a5fa";
    ctx.font = "bold 24px sans-serif";
    ctx.fillText(`CINEMATE · ${periodLabel.toUpperCase()}`, 56, 72);

    if (showHandle) {
      ctx.fillStyle = "#cbd5e1";
      ctx.font = "20px sans-serif";
      ctx.fillText(handle, 56, 108);
    }

    if (showStats) {
      ctx.fillStyle = "#f8fafc";
      ctx.font = "bold 38px sans-serif";
      ctx.fillText(
        `${stats.unique_movies_watched ?? 0} Movies · ${stats.unique_tv_watched ?? 0} TV Shows`,
        56,
        182
      );
      ctx.fillStyle = "#cbd5e1";
      ctx.font = "22px sans-serif";
      ctx.fillText(
        `${stats.total_rewatches ?? 0} Rewatches · Longest Streak: ${stats.longest_streak_days ?? 0} days`,
        56,
        226
      );
      ctx.fillText(
        `Top Genre: ${topGenre}${topDirector ? ` · Top Director: ${topDirector}` : ""}`,
        56,
        266
      );
    }

    if (showPersonality && personality.title) {
      ctx.fillStyle = "#93c5fd";
      ctx.font = "bold 28px sans-serif";
      ctx.fillText(String(personality.title).slice(0, 48), 56, 346);
      if (personality.punchline) {
        ctx.fillStyle = "#cbd5e1";
        ctx.font = "italic 19px sans-serif";
        ctx.fillText(`"${String(personality.punchline).slice(0, 74)}"`, 56, 388);
      }
    }

    ctx.fillStyle = "#64748b";
    ctx.font = "16px sans-serif";
    ctx.fillText(window.location.origin, 56, 492);
    return canvas;
  }

  function handleDownloadPng() {
    try {
      const canvas = renderCanvasPng();
      if (!canvas) {
        setStatusMsg("Image export is unavailable. Use Share / Copy Recap instead.");
        return;
      }
      const dataUrl = canvas.toDataURL("image/png");
      const link = document.createElement("a");
      link.href = dataUrl;
      link.download = "cinemate-wrapped.png";
      link.click();
      setStatusMsg("Wrapped PNG card downloaded.");
    } catch {
      setStatusMsg("Unable to export PNG. Use Share / Copy Recap instead.");
    }
  }

  async function handleShare() {
    const text = buildShareText();
    if (typeof navigator.share === "function") {
      try {
        await navigator.share({
          title: periodLabel,
          text,
          url: window.location.href,
        });
        setStatusMsg("Shared successfully.");
        return;
      } catch {
        // Fallback to clipboard
      }
    }
    try {
      await navigator.clipboard.writeText(text);
      setStatusMsg("Wrapped recap copied to clipboard!");
    } catch {
      setStatusMsg("Unable to copy automatically.");
    }
  }

  return (
    <section className="card stack">
      <div className="section-header">
        <div>
          <h3>Share Your Wrapped</h3>
          <p className="muted">Choose which personal details appear on your recap card.</p>
        </div>
        <div className="row-actions">
          <label className="chip-toggle">
            <input
              type="checkbox"
              checked={showHandle}
              onChange={(e) => setShowHandle(e.target.checked)}
            />
            <span>Include {user?.username ? `@${user.username}` : "name"}</span>
          </label>
          <label className="chip-toggle">
            <input
              type="checkbox"
              checked={showStats}
              onChange={(e) => setShowStats(e.target.checked)}
            />
            <span>Include watch stats</span>
          </label>
          <label className="chip-toggle">
            <input
              type="checkbox"
              checked={showPersonality}
              onChange={(e) => setShowPersonality(e.target.checked)}
            />
            <span>Include personality</span>
          </label>
        </div>
      </div>

      <div className="gist-share-card stack-sm" data-testid="shareable-wrapped-card">
        <div className="gist-share-brand">
          <span>CINEMATE &middot; {periodLabel.toUpperCase()}</span>
          {showHandle && <span>{handle}</span>}
        </div>
        {showStats && (
          <div className="stack-xs">
            <h3 className="gist-share-title">
              {stats.unique_movies_watched ?? 0} Movies &middot; {stats.unique_tv_watched ?? 0} TV Shows
            </h3>
            <p className="muted" style={{ margin: 0 }}>
              {stats.total_rewatches ?? 0} Rewatches &middot; Longest Streak:{" "}
              {stats.longest_streak_days ?? 0} days &middot; Top Genre: {topGenre}
            </p>
          </div>
        )}
        {showPersonality && personality.title && (
          <div className="stack-xs">
            <span className="muted" style={{ fontSize: "0.78rem" }}>
              Overall Personality (All-Time)
            </span>
            <strong style={{ color: "#93c5fd", fontSize: "1.1rem" }}>{personality.title}</strong>
            {personality.punchline && (
              <p className="gist-share-punchline">&ldquo;{personality.punchline}&rdquo;</p>
            )}
          </div>
        )}
        <div className="muted" style={{ fontSize: "0.78rem" }}>
          {window.location.origin}
        </div>
      </div>

      <div className="row-actions">
        <button type="button" className="button" onClick={handleDownloadPng}>
          Download Wrapped PNG
        </button>
        <button type="button" className="button button-secondary" onClick={handleShare}>
          Share / Copy Recap
        </button>
      </div>

      {statusMsg && (
        <p className="muted" role="status" style={{ margin: 0, fontSize: "0.86rem" }}>
          {statusMsg}
        </p>
      )}
    </section>
  );
}
