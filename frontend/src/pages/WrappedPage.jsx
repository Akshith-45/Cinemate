import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getTmdbImageUrl } from "../api/movieApi";
import { fetchWrapped } from "../api/wrappedApi";
import ShareableWrappedCard from "../components/ShareableWrappedCard";
import { useAuth } from "../context/AuthContext";

export default function WrappedPage() {
  const { user } = useAuth();
  const now = new Date();
  const [periodType, setPeriodType] = useState("year");
  const [year, setYear] = useState(now.getUTCFullYear());
  const [month, setMonth] = useState(now.getUTCMonth() + 1);
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");

  const [wrapped, setWrapped] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [slideIndex, setSlideIndex] = useState(0);

  const loadWrapped = useCallback(
    async ({ forceRefresh = false } = {}, signal) => {
      if (periodType === "custom" && (!startDate || !endDate)) {
        return;
      }
      setLoading(true);
      setError("");
      try {
        const res = await fetchWrapped(
          {
            period: periodType,
            year,
            month,
            startDate: periodType === "custom" ? startDate : undefined,
            endDate: periodType === "custom" ? endDate : undefined,
            refresh: forceRefresh,
          },
          { signal }
        );
        if (!signal?.aborted) {
          setWrapped(res.wrapped || null);
          setSlideIndex(0);
        }
      } catch (err) {
        if (err?.name !== "AbortError" && !signal?.aborted) {
          setError(err?.message || "Unable to load CineMate Wrapped.");
        }
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [periodType, year, month, startDate, endDate]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadWrapped({ forceRefresh: false }, controller.signal);
    return () => controller.abort();
  }, [loadWrapped]);

  const stats = wrapped?.viewing_stats || {};
  const prefs = wrapped?.preferences || {};
  const behaviour = wrapped?.behaviour || {};
  const personality = wrapped?.personality || {};
  const evolution = wrapped?.evolution || {};
  const posters = wrapped?.featured_posters || [];

  const slides = wrapped
    ? [
        {
          id: "cover",
          kicker: "Chapter 1 · Opening Credits",
          title: wrapped.period?.label || "CineMate Wrapped",
          body: (
            <div className="stack">
              <p className="overview-text">
                Here is the story of your cinema journey from{" "}
                <strong>{wrapped.period?.start_date}</strong> to{" "}
                <strong>{wrapped.period?.end_date}</strong>.
              </p>
              {posters.length > 0 && (
                <div className="wrapped-poster-strip">
                  {posters.map((p) => {
                    const url = getTmdbImageUrl(p.poster_path, "w185");
                    return url ? (
                      <img
                        key={`${p.media_type}:${p.tmdb_id}`}
                        src={url}
                        alt={p.title}
                        className="wrapped-strip-poster"
                      />
                    ) : null;
                  })}
                </div>
              )}
            </div>
          ),
        },
        {
          id: "totals",
          kicker: "Chapter 2 · Screen Time",
          title: `${stats.total_unique_titles ?? 0} Unique Titles Watched`,
          body: (
            <div className="wrapped-big-stats">
              <div className="wrapped-stat-block">
                <span className="wrapped-big-num">{stats.unique_movies_watched ?? 0}</span>
                <span className="muted">Unique Movies</span>
              </div>
              <div className="wrapped-stat-block">
                <span className="wrapped-big-num">{stats.unique_tv_watched ?? 0}</span>
                <span className="muted">Unique TV Shows</span>
              </div>
              <div className="wrapped-stat-block">
                <span className="wrapped-big-num">{stats.total_watch_events ?? 0}</span>
                <span className="muted">Total Watch Events</span>
              </div>
            </div>
          ),
        },
        {
          id: "rewatches",
          kicker: "Chapter 3 · Comfort Rewatches",
          title: `${stats.total_rewatches ?? 0} Rewatches Logged`,
          body: (
            <div className="stack-sm">
              <p className="overview-text">
                Out of <strong>{stats.total_watch_events ?? 0}</strong> watch events,{" "}
                <strong>{stats.total_unique_titles ?? 0}</strong> were unique titles and{" "}
                <strong>{stats.total_rewatches ?? 0}</strong> were rewatches.
              </p>
              {behaviour.most_revisited ? (
                <p className="muted">
                  Most revisited title: <strong>{behaviour.most_revisited.title}</strong> (
                  {behaviour.most_revisited.rewatches} rewatch
                  {behaviour.most_revisited.rewatches === 1 ? "" : "es"}).
                </p>
              ) : (
                <p className="muted">Every watch in this period was a fresh first-time watch.</p>
              )}
            </div>
          ),
        },
        {
          id: "genres",
          kicker: "Chapter 4 · Genre DNA",
          title: prefs.top_genres?.[0]?.name
            ? `Your #1 Genre Was ${prefs.top_genres[0].name}`
            : "Your Genre Footprint",
          body: (
            <div className="stack-sm">
              {prefs.top_genres?.length > 0 ? (
                <div className="chip-row">
                  {prefs.top_genres.map((g, idx) => (
                    <span key={g.name} className="badge">
                      #{idx + 1} {g.name} ({g.count})
                    </span>
                  ))}
                </div>
              ) : (
                <p className="muted">No genre metadata available for these titles yet.</p>
              )}
              {prefs.top_genre_combinations?.length > 0 && (
                <p className="muted">
                  Favourite pairing: <strong>{prefs.top_genre_combinations[0].combination}</strong>
                </p>
              )}
            </div>
          ),
        },
        {
          id: "talent",
          kicker: "Chapter 5 · Filmmakers & Stars",
          title: "Directors & Actors You Gravitate Toward",
          body: (
            <div className="gist-insights-grid">
              <div className="stack-xs">
                <strong>Favourite Directors</strong>
                {prefs.favourite_directors?.length > 0 ? (
                  prefs.favourite_directors.map((d) => (
                    <span key={d.name} className="muted">
                      {d.name} ({d.count})
                    </span>
                  ))
                ) : (
                  <span className="muted">Not enough director data yet.</span>
                )}
              </div>
              <div className="stack-xs">
                <strong>Favourite Actors</strong>
                {prefs.favourite_actors?.length > 0 ? (
                  prefs.favourite_actors.map((a) => (
                    <span key={a.name} className="muted">
                      {a.name} ({a.count})
                    </span>
                  ))
                ) : (
                  <span className="muted">Not enough cast data yet.</span>
                )}
              </div>
            </div>
          ),
        },
        {
          id: "rhythm",
          kicker: "Chapter 6 · Viewing Rhythm",
          title: `Longest Streak: ${stats.longest_streak_days ?? 0} Day${
            stats.longest_streak_days === 1 ? "" : "s"
          }`,
          body: (
            <div className="stack-xs">
              <p className="overview-text">
                {stats.most_active_month
                  ? `Most active month: ${stats.most_active_month.month} (${stats.most_active_month.watch_events} watches).`
                  : "No monthly peak recorded."}
              </p>
              <p className="muted">
                {stats.most_active_day_of_week
                  ? `Favourite day of the week: ${stats.most_active_day_of_week.day} (${stats.most_active_day_of_week.watch_events} watches).`
                  : ""}
              </p>
            </div>
          ),
        },
        {
          id: "verdicts",
          kicker: "Chapter 7 · Verdicts & Taste",
          title: behaviour.most_frequent_verdict
            ? `Go-To Verdict: ${behaviour.most_frequent_verdict.name}`
            : "Your Reviews & Languages",
          body: (
            <div className="stack-sm">
              <p className="muted">
                Reviews published in period: <strong>{behaviour.reviews_count ?? 0}</strong>
              </p>
              {behaviour.verdict_distribution?.length > 0 && (
                <div className="chip-row">
                  {behaviour.verdict_distribution.map((v) => (
                    <span key={v.name} className="badge">
                      {v.name} ({v.count})
                    </span>
                  ))}
                </div>
              )}
              {prefs.top_languages?.length > 0 && (
                <p className="muted">
                  Languages:{" "}
                  {prefs.top_languages.map((l) => `${l.language} (${l.count})`).join(", ")}
                </p>
              )}
            </div>
          ),
        },
        {
          id: "personality",
          kicker: "Chapter 8 · Overall Cinematic Personality (All-Time)",
          title: personality.title || "Your CineMate Gist",
          body: (
            <div className="stack-sm">
              <p className="muted" style={{ margin: 0, fontSize: "0.85rem" }}>
                Based on your overall CineMate history (all-time Gist).
              </p>
              {personality.punchline && (
                <p className="overview-text" style={{ fontStyle: "italic" }}>
                  &ldquo;{personality.punchline}&rdquo;
                </p>
              )}
              {personality.allegations?.length > 0 && (
                <ul className="gist-allegations-list">
                  {personality.allegations.map((line, i) => (
                    <li key={i}>{line}</li>
                  ))}
                </ul>
              )}
              <div>
                <Link to="/gist" className="nav-link">
                  Open Full Gist Page &rarr;
                </Link>
              </div>
            </div>
          ),
        },
        {
          id: "evolution",
          kicker: "Chapter 9 · Taste Evolution",
          title: evolution.insufficient_data ? "Your Taste Story Is Just Beginning" : "How Your Taste Evolved",
          body: (
            <div className="stack-sm">
              <p className="overview-text">{evolution.summary}</p>
              {evolution.shifts?.length > 0 && (
                <ul className="gist-allegations-list">
                  {evolution.shifts.map((s, idx) => (
                    <li key={idx}>{s.description}</li>
                  ))}
                </ul>
              )}
            </div>
          ),
        },
        {
          id: "share",
          kicker: "Chapter 10 · Roll Credits",
          title: "Your Shareable Recap",
          body: <ShareableWrappedCard wrapped={wrapped} user={user} />,
        },
      ]
    : [];

  const currentSlide = slides[slideIndex] || slides[0];

  return (
    <div className="stack-lg wrapped-page">
      <div className="page-header">
        <div>
          <h1>CineMate Wrapped</h1>
          <p className="muted">
            Your real viewing history, taste evolution, and cinematic personality recap.
          </p>
        </div>

        <div className="row-actions">
          <select
            aria-label="Wrapped period type"
            value={periodType}
            onChange={(e) => setPeriodType(e.target.value)}
          >
            <option value="year">Yearly</option>
            <option value="month">Monthly</option>
            <option value="custom">Custom Range</option>
          </select>

          {periodType === "year" && (
            <input
              type="number"
              aria-label="Wrapped year"
              value={year}
              min={2000}
              max={now.getUTCFullYear() + 1}
              onChange={(e) => setYear(Number(e.target.value) || now.getUTCFullYear())}
              style={{ width: "96px" }}
            />
          )}

          {periodType === "month" && (
            <>
              <input
                type="number"
                aria-label="Wrapped month"
                value={month}
                min={1}
                max={12}
                onChange={(e) => setMonth(Number(e.target.value) || 1)}
                style={{ width: "74px" }}
              />
              <input
                type="number"
                aria-label="Wrapped year"
                value={year}
                min={2000}
                max={now.getUTCFullYear() + 1}
                onChange={(e) => setYear(Number(e.target.value) || now.getUTCFullYear())}
                style={{ width: "96px" }}
              />
            </>
          )}

          {periodType === "custom" && (
            <>
              <input
                type="date"
                aria-label="Start date"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
              />
              <input
                type="date"
                aria-label="End date"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
              />
            </>
          )}
        </div>
      </div>

      {error && (
        <div className="alert alert-error section-error" role="alert">
          <span>{error}</span>
          <button
            type="button"
            className="button button-secondary"
            onClick={() => loadWrapped({ forceRefresh: true })}
          >
            Retry
          </button>
        </div>
      )}

      {loading ? (
        <div className="card">
          <p className="muted">Rolling your CineMate Wrapped reel...</p>
        </div>
      ) : !wrapped || wrapped.insufficient_data ? (
        <div className="card empty-state stack-sm">
          <h2 style={{ margin: 0 }}>No Completed Watches in This Period</h2>
          <p className="muted">
            Log completed movies or TV shows in this period to unlock your personalised CineMate Wrapped story.
          </p>
          <div>
            <Link to="/" className="button">
              Discover Movies
            </Link>
          </div>
        </div>
      ) : (
        <div className="stack">
          <div className="wrapped-progress" aria-label="Wrapped story chapters">
            {slides.map((s, idx) => (
              <button
                key={s.id}
                type="button"
                className={`wrapped-step-dot ${idx === slideIndex ? "is-active" : ""}`}
                aria-label={`Go to ${s.kicker}`}
                onClick={() => setSlideIndex(idx)}
              />
            ))}
          </div>

          <section className="card wrapped-story-stage stack" data-testid={`wrapped-slide-${currentSlide.id}`}>
            <span className="wrapped-kicker">{currentSlide.kicker}</span>
            <h2 className="wrapped-slide-title">{currentSlide.title}</h2>
            {currentSlide.body}

            <div className="wrapped-nav-row">
              <button
                type="button"
                className="button button-secondary"
                disabled={slideIndex === 0}
                onClick={() => setSlideIndex((i) => Math.max(0, i - 1))}
              >
                &larr; Previous
              </button>
              <span className="muted" style={{ fontSize: "0.85rem" }}>
                {slideIndex + 1} / {slides.length}
              </span>
              <button
                type="button"
                className="button"
                disabled={slideIndex === slides.length - 1}
                onClick={() => setSlideIndex((i) => Math.min(slides.length - 1, i + 1))}
              >
                Next &rarr;
              </button>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
