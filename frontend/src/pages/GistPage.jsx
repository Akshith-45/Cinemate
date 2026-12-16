import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { fetchMyGist, regenerateMyGist } from "../api/gistApi";
import ShareableGistCard from "../components/ShareableGistCard";
import { useAuth } from "../context/AuthContext";

export default function GistPage() {
  const { user } = useAuth();
  const [gist, setGist] = useState(null);
  const [loading, setLoading] = useState(true);
  const [regenerating, setRegenerating] = useState(false);
  const [error, setError] = useState("");

  const loadGist = useCallback(async (signal) => {
    setLoading(true);
    setError("");
    try {
      const res = await fetchMyGist({ signal });
      if (!signal?.aborted) setGist(res.gist || null);
    } catch (err) {
      if (err?.name !== "AbortError" && !signal?.aborted) {
        setError(err?.message || "Unable to load your cinematic Gist.");
      }
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    loadGist(controller.signal);
    return () => controller.abort();
  }, [loadGist]);

  async function handleRegenerate() {
    setRegenerating(true);
    setError("");
    try {
      const res = await regenerateMyGist();
      setGist(res.gist || null);
    } catch (err) {
      setError(err?.message || "Unable to regenerate your Gist right now.");
    } finally {
      setRegenerating(false);
    }
  }

  const gistBody = gist?.gist && typeof gist.gist === "object" ? gist.gist : gist;
  const evidence = gist?.evidence_snapshot || {};
  const topGenres = evidence.top_genres || [];
  const topDirectors = evidence.top_directors || [];
  const topActors = evidence.top_actors || [];
  const topCombos = evidence.top_genre_combinations || [];
  const evolving = evidence.evolving_interests || {};
  const isInsufficient = Boolean(gist?.insufficient_activity || gistBody?.status === "insufficient_activity");

  return (
    <div className="stack-lg">
      <div className="page-header">
        <div>
          <h1>Your Cinematic Gist</h1>
          <p className="muted">
            An evidence-backed personality portrait built from what you actually watch, rewatch, and review.
          </p>
        </div>
        <div className="row-actions">
          <Link to="/wrapped" className="button button-secondary">
            Open CineMate Wrapped
          </Link>
          <button
            type="button"
            className="button"
            disabled={loading || regenerating}
            onClick={handleRegenerate}
          >
            {regenerating ? "Regenerating..." : "Regenerate Gist"}
          </button>
        </div>
      </div>

      {error && (
        <div className="alert alert-error section-error" role="alert">
          <span>{error}</span>
          <button type="button" className="button button-secondary" onClick={() => loadGist()}>
            Retry
          </button>
        </div>
      )}

      {loading ? (
        <div className="card">
          <p className="muted">Analysing your CineMate watch history...</p>
        </div>
      ) : !gist ? (
        <div className="card empty-state">
          <p className="muted">No cinematic Gist available yet.</p>
        </div>
      ) : isInsufficient ? (
        <section className="card stack">
          <span className="badge">Building Your Profile</span>
          <h2 style={{ margin: 0 }}>{gistBody.title}</h2>
          <p className="overview-text">{gistBody.punchline}</p>
          <div className="row-actions">
            <Link to="/" className="button">
              Explore Movies
            </Link>
            <Link to="/profile?tab=preferences" className="button button-secondary">
              Set Taste Preferences
            </Link>
          </div>
        </section>
      ) : (
        <>
          <section className="card stack">
            <div className="section-header">
              <span className="badge">
                Confidence: {Math.round(Number(gist.confidence || 0) * 100)}% &middot;{" "}
                {evidence.watched_count ?? 0} watched titles
              </span>
              <span className="muted" style={{ fontSize: "0.82rem" }}>
                Version {gist.version || 1} &middot; Source: {gistBody.provider_used || gist.provider_used || "evidence_composer"}
              </span>
            </div>

            <h2 style={{ margin: 0, fontSize: "1.75rem" }}>{gistBody.title}</h2>
            {gistBody.allegation && (
              <p style={{ margin: 0, fontWeight: 600 }}>
                {gistBody.allegation}
              </p>
            )}
            {gistBody.roast && (
              <p className="overview-text" style={{ margin: 0 }}>
                {gistBody.roast}
              </p>
            )}
            {gistBody.punchline && (
              <p className="overview-text" style={{ fontStyle: "italic" }}>
                &ldquo;{gistBody.punchline}&rdquo;
              </p>
            )}

            {gistBody.allegations?.length > 0 && (
              <div className="stack-xs">
                <h3>The Evidence Against You</h3>
                <ul className="gist-allegations-list">
                  {gistBody.allegations.map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              </div>
            )}

            {(gistBody.red_flags?.length > 0 || gistBody.green_flags?.length > 0) && (
              <div className="gist-insights-grid">
                {gistBody.red_flags?.length > 0 && (
                  <div className="stack-xs">
                    <h3>Red Flags</h3>
                    <ul className="gist-allegations-list">
                      {gistBody.red_flags.map((flag, idx) => (
                        <li key={idx}>{flag}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {gistBody.green_flags?.length > 0 && (
                  <div className="stack-xs">
                    <h3>Green Flags</h3>
                    <ul className="gist-allegations-list">
                      {gistBody.green_flags.map((flag, idx) => (
                        <li key={idx}>{flag}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}

            {gistBody.obsessions?.length > 0 && (
              <div className="stack-xs">
                <h3>Cinematic Obsessions</h3>
                <div className="chip-row">
                  {gistBody.obsessions.map((obs, idx) => (
                    <span key={idx} className="badge">
                      {obs}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {gistBody.evidence_highlights?.length > 0 && (
              <div className="stack-xs">
                <h3>Receipts</h3>
                <ul className="gist-allegations-list">
                  {gistBody.evidence_highlights.map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              </div>
            )}
          </section>

          <section className="gist-insights-grid">
            <div className="card stack-sm">
              <h3>Favourite Genres</h3>
              {topGenres.length === 0 ? (
                <p className="muted">Not enough genre signal yet.</p>
              ) : (
                <div className="chip-row">
                  {topGenres.map((g) => (
                    <span key={g.name || g} className="badge">
                      {g.name || g}
                      {g.count ? ` (${g.count})` : ""}
                    </span>
                  ))}
                </div>
              )}
              {topCombos.length > 0 && (
                <p className="muted" style={{ fontSize: "0.85rem", margin: 0 }}>
                  Top combo: {topCombos[0].combination || topCombos[0].name}
                </p>
              )}
            </div>

            <div className="card stack-sm">
              <h3>Directors &amp; Actors</h3>
              {topDirectors.length === 0 && topActors.length === 0 ? (
                <p className="muted">Watch more titles to surface recurring directors and actors.</p>
              ) : (
                <div className="stack-xs">
                  {topDirectors.length > 0 && (
                    <div>
                      <span className="muted" style={{ fontSize: "0.82rem" }}>Directors: </span>
                      <strong>{topDirectors.map((d) => d.name || d).join(", ")}</strong>
                    </div>
                  )}
                  {topActors.length > 0 && (
                    <div>
                      <span className="muted" style={{ fontSize: "0.82rem" }}>Actors: </span>
                      <strong>{topActors.map((a) => a.name || a).join(", ")}</strong>
                    </div>
                  )}
                </div>
              )}
            </div>

            <div className="card stack-sm">
              <h3>Viewing Behaviour</h3>
              <p className="muted" style={{ margin: 0 }}>
                Watched: <strong>{evidence.watched_count ?? 0}</strong> &middot; Rewatches:{" "}
                <strong>{evidence.rewatch_count ?? 0}</strong>
              </p>
              {typeof evidence.average_rating === "number" && (
                <p className="muted" style={{ margin: 0 }}>
                  Average rating: <strong>{evidence.average_rating.toFixed(1)}/10</strong>
                </p>
              )}
              {evolving.rising_genres?.length > 0 && (
                <p className="muted" style={{ margin: 0, fontSize: "0.85rem" }}>
                  Rising interest: {evolving.rising_genres.join(", ")}
                </p>
              )}
            </div>
          </section>

          <ShareableGistCard gist={gist} user={user} />
        </>
      )}
    </div>
  );
}
