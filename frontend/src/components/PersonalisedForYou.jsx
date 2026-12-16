import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  fetchHiddenGems,
  fetchHomepageRecommendations,
  submitRecommendationFeedback,
} from "../api/recommendationApi";
import MovieGridSkeleton from "./MovieGridSkeleton";
import RecommendedMovieCard from "./RecommendedMovieCard";

const MEDIA_FILTERS = [
  { value: "all", label: "All" },
  { value: "movie", label: "Movies" },
  { value: "tv", label: "TV Shows" },
];

export default function PersonalisedForYou() {
  const [mediaType, setMediaType] = useState("all");
  const [homepageLoading, setHomepageLoading] = useState(true);
  const [homepageError, setHomepageError] = useState("");
  const [homepageData, setHomepageData] = useState({ sections: [], cold_start: false });

  const [hiddenGemsLoading, setHiddenGemsLoading] = useState(true);
  const [hiddenGemsError, setHiddenGemsError] = useState("");
  const [hiddenGemsItems, setHiddenGemsItems] = useState([]);

  const [busyKey, setBusyKey] = useState("");
  const [feedbackError, setFeedbackError] = useState("");

  const loadHomepage = useCallback(
    async ({ forceRefresh = false } = {}, signal) => {
      setHomepageLoading(true);
      setHomepageError("");
      try {
        const hp = await fetchHomepageRecommendations(
          { mediaType, sectionLimit: 8, forceRefresh },
          { signal }
        );
        if (signal?.aborted) return;
        setHomepageData(hp || { sections: [], cold_start: false });
      } catch (err) {
        if (err?.name === "AbortError" || signal?.aborted) return;
        setHomepageError(err?.message || "Unable to load personalised recommendations right now.");
      } finally {
        if (!signal?.aborted) {
          setHomepageLoading(false);
        }
      }
    },
    [mediaType]
  );

  const loadHiddenGems = useCallback(
    async ({ forceRefresh = false } = {}, signal) => {
      setHiddenGemsLoading(true);
      setHiddenGemsError("");
      try {
        const gemsRes = await fetchHiddenGems(
          { mediaType, page: 1, limit: 8, forceRefresh },
          { signal }
        );
        if (signal?.aborted) return;
        setHiddenGemsItems(gemsRes?.items || []);
      } catch (err) {
        if (err?.name === "AbortError" || signal?.aborted) return;
        setHiddenGemsError(err?.message || "Unable to load hidden gems right now.");
      } finally {
        if (!signal?.aborted) {
          setHiddenGemsLoading(false);
        }
      }
    },
    [mediaType]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadHomepage({ forceRefresh: false }, controller.signal);
    loadHiddenGems({ forceRefresh: false }, controller.signal);
    return () => controller.abort();
  }, [loadHomepage, loadHiddenGems]);

  const { deduplicatedHomepageSections, hasHomepageHiddenGems, deduplicatedHiddenGems } =
    useMemo(() => {
      const seen = new Set();
      const rawSections = homepageData.sections || [];
      const hpSections = [];

      for (const sec of rawSections) {
        const uniqueItems = [];
        for (const item of sec.items || []) {
          if (!item || item.tmdb_id === undefined || item.tmdb_id === null) continue;
          const mtype = item.media_type === "tv" ? "tv" : "movie";
          const key = `${mtype}:${item.tmdb_id}`;
          if (seen.has(key)) continue;
          seen.add(key);
          uniqueItems.push(item);
        }
        if (uniqueItems.length > 0) {
          hpSections.push({ ...sec, items: uniqueItems });
        }
      }

      const hasGemsInHomepage = hpSections.some((sec) => sec.key === "hidden_gems");
      const uniqueGems = [];
      if (!hasGemsInHomepage) {
        for (const item of hiddenGemsItems || []) {
          if (!item || item.tmdb_id === undefined || item.tmdb_id === null) continue;
          const mtype = item.media_type === "tv" ? "tv" : "movie";
          const key = `${mtype}:${item.tmdb_id}`;
          if (seen.has(key)) continue;
          seen.add(key);
          uniqueGems.push(item);
        }
      }

      return {
        deduplicatedHomepageSections: hpSections,
        hasHomepageHiddenGems: hasGemsInHomepage,
        deduplicatedHiddenGems: uniqueGems,
      };
    }, [homepageData, hiddenGemsItems]);

  const handleFeedback = useCallback(async (item, feedbackType) => {
    const mtype = item.media_type === "tv" ? "tv" : "movie";
    const key = `${mtype}:${item.tmdb_id}`;
    setBusyKey(key);
    setFeedbackError("");
    try {
      await submitRecommendationFeedback({
        tmdbId: item.tmdb_id,
        mediaType: mtype,
        feedbackType,
      });

      const removeFromLists = feedbackType === "not_interested" || feedbackType === "already_watched";
      const updateItems = (list) =>
        removeFromLists
          ? list.filter((it) => `${it.media_type === "tv" ? "tv" : "movie"}:${it.tmdb_id}` !== key)
          : list.map((it) =>
              `${it.media_type === "tv" ? "tv" : "movie"}:${it.tmdb_id}` === key
                ? { ...it, user_feedback: feedbackType }
                : it
            );

      setHomepageData((prev) => ({
        ...prev,
        sections: (prev.sections || []).map((sec) => ({
          ...sec,
          items: updateItems(sec.items || []),
        })),
      }));
      setHiddenGemsItems((prev) => updateItems(prev));
    } catch (err) {
      setFeedbackError(err?.message || "Unable to save recommendation feedback.");
    } finally {
      setBusyKey("");
    }
  }, []);

  return (
    <div className="stack-lg personalised-for-you" data-testid="personalised-for-you">
      <header className="for-you-header" data-testid="for-you-header">
        <div className="for-you-heading-row">
          <div>
            <h2>For You</h2>
            <p className="for-you-subtitle muted">
              {homepageData.cold_start ? (
                <>
                  Starting picks based on your preferences &mdash;{" "}
                  <Link to="/profile?tab=preferences" className="nav-link">
                    set your taste preferences
                  </Link>{" "}
                  or review titles to unlock deeper personalisation.
                </>
              ) : (
                "Personalised recommendations, explanations, and Hidden Gems tailored to your CineMate taste."
              )}
            </p>
          </div>
          <div className="pill-row" role="group" aria-label="Recommendation media filter">
            {MEDIA_FILTERS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                className={`pill ${mediaType === opt.value ? "pill-active" : ""}`}
                onClick={() => setMediaType(opt.value)}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>
      </header>

      {feedbackError && (
        <div className="alert alert-error" role="alert">
          {feedbackError}
        </div>
      )}

      {homepageLoading && (
        <section
          className="stack-sm for-you-subsection"
          data-testid="rec-subsection-loading-homepage"
        >
          <div className="section-header">
            <div>
              <h3>Your Next Obsession</h3>
              <p className="muted">Personalised picks tailored to your taste profile.</p>
            </div>
          </div>
          <MovieGridSkeleton count={6} />
        </section>
      )}

      {!homepageLoading && homepageError && (
        <section
          className="stack-sm for-you-subsection"
          data-testid="rec-subsection-error-homepage"
        >
          <div className="section-header">
            <div>
              <h3>Personalised Picks</h3>
            </div>
          </div>
          <div className="alert alert-error section-error" role="alert">
            <span>{homepageError}</span>
            <button
              type="button"
              className="button button-secondary"
              onClick={() => loadHomepage({ forceRefresh: true })}
            >
              Retry
            </button>
          </div>
        </section>
      )}

      {!homepageLoading && !homepageError && deduplicatedHomepageSections.length === 0 && (
        <section
          className="stack-sm for-you-subsection"
          data-testid="rec-subsection-empty-homepage"
        >
          <div className="card empty-state">
            <p className="muted">
              No personalised recommendations yet. Explore movies below or set your taste preferences to get started.
            </p>
          </div>
        </section>
      )}

      {!homepageLoading &&
        !homepageError &&
        deduplicatedHomepageSections.map((section) => (
          <section
            key={section.key}
            className="stack-sm for-you-subsection"
            data-testid={`rec-section-${section.key}`}
          >
            <div className="section-header">
              <div>
                <h3>{section.title}</h3>
                {section.subtitle && <p className="muted">{section.subtitle}</p>}
              </div>
            </div>
            <div className="movie-grid">
              {section.items.map((item) => (
                <RecommendedMovieCard
                  key={`${item.media_type}:${item.tmdb_id}`}
                  item={item}
                  onFeedback={handleFeedback}
                  busyKey={busyKey}
                />
              ))}
            </div>
          </section>
        ))}

      {!hasHomepageHiddenGems && (
        <section
          className="stack-sm for-you-subsection"
          data-testid="rec-section-hidden_gems"
        >
          <div className="section-header">
            <div>
              <h3>Hidden Gems for Your Taste</h3>
              <p className="muted">
                Lesser-known, high-quality titles aligned with what you enjoy.
              </p>
            </div>
          </div>

          {hiddenGemsLoading && <MovieGridSkeleton count={6} />}

          {!hiddenGemsLoading && hiddenGemsError && (
            <div className="alert alert-error section-error" role="alert">
              <span>{hiddenGemsError}</span>
              <button
                type="button"
                className="button button-secondary"
                onClick={() => loadHiddenGems({ forceRefresh: true })}
              >
                Retry
              </button>
            </div>
          )}

          {!hiddenGemsLoading && !hiddenGemsError && deduplicatedHiddenGems.length === 0 && (
            <div className="card empty-state">
              <p className="muted">No hidden gems match this filter yet.</p>
            </div>
          )}

          {!hiddenGemsLoading && !hiddenGemsError && deduplicatedHiddenGems.length > 0 && (
            <div className="movie-grid">
              {deduplicatedHiddenGems.map((item) => (
                <RecommendedMovieCard
                  key={`${item.media_type}:${item.tmdb_id}`}
                  item={item}
                  onFeedback={handleFeedback}
                  busyKey={busyKey}
                />
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
