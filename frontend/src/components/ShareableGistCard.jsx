import { useState } from "react";

export default function ShareableGistCard({ gist, user }) {
  const [showHandle, setShowHandle] = useState(true);
  const [showGenres, setShowGenres] = useState(true);
  const [shareStatus, setShareStatus] = useState("");

  const gistBody = gist?.gist && typeof gist.gist === "object" ? gist.gist : gist;
  const evidence = gist?.evidence_snapshot || {};
  const topGenres = (evidence.top_genres || []).slice(0, 4).map((g) => g.name || g);
  const allegations = (gistBody?.observations || gistBody?.allegations || []).slice(0, 3);
  const displayTitle = gistBody?.headline || gistBody?.title || "";
  const displayPunchline = gistBody?.verdict_line || gistBody?.punchline || gistBody?.vibe_summary || "";
  const handle = user?.username ? `@${user.username}` : user?.display_name || "CineMate Member";

  function buildShareText() {
    const parts = [
      `My CineMate Cinematic Personality: "${displayTitle}"`,
      displayPunchline ? `"${displayPunchline}"` : "",
      showGenres && topGenres.length > 0 ? `Top Genres: ${topGenres.join(", ")}` : "",
      showHandle ? `— ${handle} on CineMate` : "— CineMate",
      window.location.origin,
    ].filter(Boolean);
    return parts.join("\n");
  }

  function renderCanvasPng() {
    const canvas = document.createElement("canvas");
    canvas.width = 960;
    canvas.height = 540;
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;

    // Gradient backdrop
    const grad = ctx.createLinearGradient(0, 0, 960, 540);
    grad.addColorStop(0, "#0f172a");
    grad.addColorStop(0.6, "#1e1b4b");
    grad.addColorStop(1, "#090d16");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, 960, 540);

    // Border
    ctx.strokeStyle = "rgba(96, 165, 250, 0.4)";
    ctx.lineWidth = 4;
    ctx.strokeRect(20, 20, 920, 500);

    // Brand
    ctx.fillStyle = "#60a5fa";
    ctx.font = "bold 24px sans-serif";
    ctx.fillText("CINEMATE · CINEMATIC GIST", 56, 72);

    if (showHandle) {
      ctx.fillStyle = "#cbd5e1";
      ctx.font = "20px sans-serif";
      ctx.fillText(handle, 56, 108);
    }

    // Personality Title
    ctx.fillStyle = "#f8fafc";
    ctx.font = "bold 40px sans-serif";
    ctx.fillText((gistBody?.title || "").slice(0, 44), 56, 180);

    // Allegations
    ctx.fillStyle = "#cbd5e1";
    ctx.font = "20px sans-serif";
    let y = 240;
    for (const line of allegations) {
      ctx.fillText(`• ${String(line).slice(0, 74)}`, 56, y);
      y += 38;
    }

    // Punchline
    if (gistBody?.punchline) {
      ctx.fillStyle = "#93c5fd";
      ctx.font = "italic 22px sans-serif";
      ctx.fillText(`"${String(gistBody.punchline).slice(0, 76)}"`, 56, 405);
    }

    // Genres & URL footer
    if (showGenres && topGenres.length > 0) {
      ctx.fillStyle = "#94a3b8";
      ctx.font = "18px sans-serif";
      ctx.fillText(`Top Genres: ${topGenres.join(" · ")}`, 56, 465);
    }
    ctx.fillStyle = "#64748b";
    ctx.font = "16px sans-serif";
    ctx.fillText(window.location.origin, 56, 498);

    return canvas;
  }

  function handleDownloadPng() {
    try {
      const canvas = renderCanvasPng();
      if (!canvas) {
        setShareStatus("Image export is unavailable in this browser. Use Copy Share Text instead.");
        return;
      }
      const dataUrl = canvas.toDataURL("image/png");
      const link = document.createElement("a");
      link.href = dataUrl;
      link.download = "cinemate-gist-card.png";
      link.click();
      setShareStatus("Gist card PNG downloaded.");
    } catch {
      setShareStatus("Unable to export PNG. Use Copy Share Text instead.");
    }
  }

  async function handleShare() {
    const text = buildShareText();
    if (typeof navigator.share === "function") {
      try {
        await navigator.share({
          title: `CineMate Gist: ${gistBody?.title || ""}`,
          text,
          url: window.location.href,
        });
        setShareStatus("Shared successfully.");
        return;
      } catch {
        // User cancelled or share unsupported; fall back to clipboard
      }
    }
    try {
      await navigator.clipboard.writeText(text);
      setShareStatus("Gist share summary copied to clipboard!");
    } catch {
      setShareStatus("Copy failed — select and copy your Gist text above.");
    }
  }

  return (
    <section className="card stack">
      <div className="section-header">
        <div>
          <h2>Shareable Personality Card</h2>
          <p className="muted">Control what appears on your card before downloading or sharing.</p>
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
              checked={showGenres}
              onChange={(e) => setShowGenres(e.target.checked)}
            />
            <span>Include top genres</span>
          </label>
        </div>
      </div>

      <div className="gist-share-card stack-sm" data-testid="shareable-gist-card">
        <div className="gist-share-brand">
          <span>CINEMATE &middot; CINEMATIC GIST</span>
          {showHandle && <span>{handle}</span>}
        </div>
        <h3 className="gist-share-title">{gistBody?.title}</h3>
        {gistBody?.provider_status === "fallback" && (
          <span className="badge">Evidence-based fallback</span>
        )}
        {allegations.length > 0 && (
          <ul className="gist-share-list">
            {allegations.map((item, idx) => (
              <li key={idx}>{item}</li>
            ))}
          </ul>
        )}
        {gistBody?.punchline && <p className="gist-share-punchline">&ldquo;{gistBody.punchline}&rdquo;</p>}
        {showGenres && topGenres.length > 0 && (
          <div className="chip-row">
            {topGenres.map((genre) => (
              <span key={genre} className="badge">
                {genre}
              </span>
            ))}
          </div>
        )}
        <div className="gist-share-footer">
          <span>{window.location.origin}</span>
        </div>
      </div>

      <div className="row-actions cm-gist-share-actions">
        <button type="button" className="button" onClick={handleDownloadPng}>
          Download Card Image
        </button>
        <button type="button" className="button button-secondary" onClick={handleShare}>
          Share / Copy Gist
        </button>
      </div>

      {shareStatus && (
        <p className="muted" role="status" style={{ margin: 0, fontSize: "0.86rem" }}>
          {shareStatus}
        </p>
      )}
    </section>
  );
}
