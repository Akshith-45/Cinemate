import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { fetchMyGist, regenerateMyGist } from "../api/gistApi";
import ShareableGistCard from "../components/ShareableGistCard";
import { useAuth } from "../context/AuthContext";

const HUMOUR_LEVELS = [
  { level: 1, label: "1 · Playful" },
  { level: 2, label: "2 · Sarcastic" },
  { level: 3, label: "3 · Spicy" },
  { level: 4, label: "4 · Savage" },
  { level: 5, label: "5 · Unhinged" },
];

const GIST_LANGUAGES = [
  { value: "en", label: "English" },
  { value: "hi", label: "Hindi" },
  { value: "hinglish", label: "Hinglish" },
];

export default function GistPage() {
  const { user } = useAuth();
  const [gist, setGist] = useState(null);
  const [loading, setLoading] = useState(true);
  const [regenerating, setRegenerating] = useState(false);
  const [error, setError] = useState("");
  const [failedAction, setFailedAction] = useState("load");
  const [humourLevel, setHumourLevel] = useState(null);
  const [language, setLanguage] = useState("en");
  const regenSeqRef = useRef(0);

  const loadGist = useCallback(async (signal, { forceRefresh = false } = {}) => {
    setLoading(true);
    setError("");
    try {
      const res = await fetchMyGist({ signal, forceRefresh });
      if (!signal?.aborted && res?.gist) {
        setGist(res.gist);
      }
    } catch (err) {
      if (err?.name !== "AbortError" && err?.code !== "REQUEST_ABORTED" && !signal?.aborted) {
        setFailedAction("load");
        setError("Unable to load your Gist right now.");
      }
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    loadGist(controller.signal);
    return () => {
      controller.abort();
      regenSeqRef.current += 1;
    };
  }, [loadGist]);

  async function handleRegenerate(nextLevel = humourLevel, nextLang = language) {
    const seq = ++regenSeqRef.current;
    setRegenerating(true);
    setError("");
    try {
      const res = await regenerateMyGist({
        humourLevel: nextLevel,
        language: nextLang,
      });
      if (regenSeqRef.current === seq && res?.gist) {
        setGist(res.gist);
      }
    } catch (err) {
      if (regenSeqRef.current === seq) {
        setFailedAction("regenerate");
        setError("Unable to refresh your Gist right now.");
      }
    } finally {
      if (regenSeqRef.current === seq) {
        setRegenerating(false);
      }
    }
  }

  const gistBody = gist?.gist && typeof gist.gist === "object" ? gist.gist : gist;
  const evidence = gist?.evidence_snapshot || {};
  const topGenres = evidence.top_genres || [];
  const topDirectors = evidence.top_directors || [];
  const topActors = evidence.top_actors || [];
  const topCombos = evidence.top_genre_combinations || [];
  const evolving = evidence.evolving_interests || {};
  const totalRewatches = evidence.total_rewatches ?? evidence.rewatch_count ?? 0;
  const topCombo =
    topCombos[0]?.combo || topCombos[0]?.combination || topCombos[0]?.name || "";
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
            onClick={() => handleRegenerate()}
          >
            {regenerating ? "Regenerating..." : "Regenerate Gist"}
          </button>
        </div>
      </div>

      <div className="card gist-controls-bar" role="region" aria-label="Gist humour and language controls">
        <div className="gist-control-group">
          <span className="muted" style={{ fontSize: "0.82rem", fontWeight: 600 }}>Humour Level</span>
          <div className="pill-row">
            {HUMOUR_LEVELS.map((item) => {
              const activeLevel = humourLevel ?? gistBody?.humour_intensity?.level;
              return (
                <button
                  key={item.level}
                  type="button"
                  className={`pill ${Number(activeLevel) === item.level ? "pill-active" : ""}`}
                  disabled={regenerating}
                  onClick={() => {
                    setHumourLevel(item.level);
                    handleRegenerate(item.level, language);
                  }}
                >
                  {item.label}
                </button>
              );
            })}
          </div>
        </div>
        <div className="gist-control-group">
          <span className="muted" style={{ fontSize: "0.82rem", fontWeight: 600 }}>Language</span>
          <div className="pill-row">
            {GIST_LANGUAGES.map((lang) => (
              <button
                key={lang.value}
                type="button"
                className={`pill ${language === lang.value ? "pill-active" : ""}`}
                disabled={regenerating}
                onClick={() => {
                  setLanguage(lang.value);
                  handleRegenerate(humourLevel, lang.value);
                }}
              >
                {lang.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {error && gist && (
        <div className="alert alert-error section-error" role="alert">
          <span>{error}</span>
          <button
            type="button"
            className="button button-secondary"
            onClick={() => (failedAction === "regenerate" ? handleRegenerate() : loadGist(undefined, { forceRefresh: true }))}
          >
            Retry
          </button>
        </div>
      )}

      {loading && !gist ? (
        <div className="card stack" data-testid="gist-skeleton" aria-busy="true" aria-label="Loading Gist">
          <div className="skeleton-pill" />
          <div className="skeleton-line skeleton-line-lg" />
          <div className="skeleton-line" />
          <div className="skeleton-line skeleton-line-sm" />
        </div>
      ) : !gist ? (
        <div className="card empty-state stack-sm" role="status">
          <p className="muted" style={{ margin: 0 }}>
            {error || "No cinematic Gist available yet."}
          </p>
          <div>
            <button
              type="button"
              className="button button-secondary"
              onClick={() => (failedAction === "regenerate" ? handleRegenerate() : loadGist(undefined, { forceRefresh: true }))}
            >
              Retry
            </button>
          </div>
        </div>
      ) : isInsufficient ? (
        <section className="card stack">
          <div className="row-actions" style={{ justifyContent: "space-between", alignItems: "center" }}>
            <span className="badge">Building Your Profile</span>
            <span className="badge" data-testid="gist-progress-badge">
              {Math.min(
                Number(evidence.total_signals ?? gistBody?.progress?.current_signals ?? evidence.watched_count ?? 0),
                Number(evidence.min_signals_required ?? gistBody?.progress?.required_signals ?? 3)
              )}{" "}
              / {Number(evidence.min_signals_required ?? gistBody?.progress?.required_signals ?? 3)} signals logged
            </span>
          </div>
          <h2 style={{ margin: 0 }}>{gistBody.headline || gistBody.title}</h2>
          <p className="overview-text">
            {gistBody.verdict_line ||
              gistBody.punchline ||
              "Log at least 3 cinematic signals (watches, ratings, rewatches, likes, or reviews) to unlock your Cinematic Gist."}
          </p>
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
          <section className="card cm-gist-main-card">
            <div className="cm-gist-meta-bar">
              <span className="badge cm-gist-confidence-pill">
                Confidence: {Math.round(Number(gist.confidence || 0) * 100)}% &middot;{" "}
                {evidence.watched_count ?? 0} watched titles
              </span>
              <span className="cm-gist-version-label">
                Version {gist.version || 1} &middot;{" "}
                {(() => {
                  if (gistBody.provider_status === "fallback") {
                    return "Evidence-based fallback";
                  }
                  const rawProvider = String(gistBody.provider_used || gist.provider_used || "").trim().toLowerCase();
                  if (rawProvider === "gemini") return "Generated with Gemini";
                  if (rawProvider === "groq") return "Generated with Groq";
                  if (rawProvider) return `Generated with ${rawProvider.charAt(0).toUpperCase()}${rawProvider.slice(1)}`;
                  return "Generated with Gemini";
                })()}
              </span>
            </div>

            <div className="cm-gist-hero-copy">
              <h2 className="cm-gist-title">{gistBody.headline || gistBody.title}</h2>
              {(gistBody.vibe_summary || gistBody.allegation) && (
                <p className="cm-gist-allegation">
                  {gistBody.vibe_summary || gistBody.allegation}
                </p>
              )}
              {(gistBody.narrative || gistBody.roast) && (
                <div className="stack-xs">
                  {String(gistBody.narrative || gistBody.roast)
                    .split(/\n{2,}/)
                    .filter((para) => para.trim())
                    .map((para, idx) => (
                      <p key={idx} className="overview-text cm-gist-roast">
                        {para.trim()}
                      </p>
                    ))}
                </div>
              )}
              {(gistBody.verdict_line || gistBody.punchline) && (
                <p className="overview-text cm-gist-quote">
                  &ldquo;{gistBody.verdict_line || gistBody.punchline}&rdquo;
                </p>
              )}
            </div>

            {(gistBody.observations || gistBody.allegations)?.length > 0 && (
              <div className="cm-gist-section stack-xs">
                <h3 className="cm-gist-section-title">Receipts &amp; Callouts</h3>
                <ul className="gist-allegations-list">
                  {(gistBody.observations || gistBody.allegations).map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              </div>
            )}

            {(gistBody.tags || gistBody.obsessions)?.length > 0 && (
              <div className="cm-gist-section stack-xs">
                <h3 className="cm-gist-section-title">Vibe &amp; Obsessions</h3>
                <div className="chip-row">
                  {(gistBody.tags || gistBody.obsessions).map((obs, idx) => (
                    <span key={idx} className="badge cm-gist-obsession-pill">
                      {obs}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </section>

          <section className="gist-insights-grid">
            <div className="card cm-gist-insight-card stack-sm">
              <h3>Favourite Genres</h3>
              {topGenres.length === 0 ? (
                <p className="muted">Not enough genre signal yet.</p>
              ) : (
                <div className="cm-genre-pill-list">
                  {topGenres.map((g) => (
                    <span key={g.name || g} className="cm-genre-pill">
                      <span>{g.name || g}</span>
                      {g.count ? <span className="cm-genre-count">{g.count}</span> : null}
                    </span>
                  ))}
                </div>
              )}
              {topCombos.length > 0 && (
                <p className="cm-gist-subnote">
                  Top combo: {topCombo}
                </p>
              )}
            </div>

            <div className="card cm-gist-insight-card stack-sm">
              <h3>Directors &amp; Actors</h3>
              {topDirectors.length === 0 && topActors.length === 0 ? (
                <p className="muted">Watch more titles to surface recurring directors and actors.</p>
              ) : (
                <div className="cm-credits-stack">
                  {topDirectors.length > 0 && (
                    <div className="cm-credit-group">
                      <span className="cm-credit-label">Directors</span>
                      <p className="cm-credit-names">
                        {topDirectors.map((d) => d.name || d).join(", ")}
                      </p>
                    </div>
                  )}
                  {topActors.length > 0 && (
                    <div className="cm-credit-group">
                      <span className="cm-credit-label">Actors</span>
                      <p className="cm-credit-names">
                        {topActors.map((a) => a.name || a).join(", ")}
                      </p>
                    </div>
                  )}
                </div>
              )}
            </div>

            <div className="card cm-gist-insight-card stack-sm">
              <h3>Viewing Behaviour</h3>
              <div className="cm-stat-row">
                <div className="cm-stat-box">
                  <span className="cm-stat-value">{evidence.watched_count ?? 0}</span>
                  <span className="cm-stat-label">Watched</span>
                </div>
                <div className="cm-stat-box">
                  <span className="cm-stat-value">{totalRewatches}</span>
                  <span className="cm-stat-label">Rewatches</span>
                </div>
                {typeof evidence.average_rating === "number" && (
                  <div className="cm-stat-box">
                    <span className="cm-stat-value">{evidence.average_rating.toFixed(1)}/10</span>
                    <span className="cm-stat-label">Avg Rating</span>
                  </div>
                )}
              </div>
              {evolving.rising_genres?.length > 0 && (
                <p className="cm-gist-subnote">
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
