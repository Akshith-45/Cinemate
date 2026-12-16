import { useEffect, useState } from "react";
import { fetchPreferences, resetPreferences, savePreferences } from "../api/preferenceApi";

const GENRE_OPTIONS = [
  "Action",
  "Adventure",
  "Animation",
  "Comedy",
  "Crime",
  "Documentary",
  "Drama",
  "Family",
  "Fantasy",
  "History",
  "Horror",
  "Mystery",
  "Romance",
  "Science Fiction",
  "Thriller",
];

const LANGUAGE_OPTIONS = [
  { key: "en", label: "English" },
  { key: "hi", label: "Hindi" },
  { key: "ta", label: "Tamil" },
  { key: "te", label: "Telugu" },
  { key: "ml", label: "Malayalam" },
  { key: "ko", label: "Korean" },
  { key: "ja", label: "Japanese" },
  { key: "fr", label: "French" },
  { key: "es", label: "Spanish" },
];

const THEME_OPTIONS = [
  "Psychological",
  "Time Travel",
  "Dystopia",
  "Survival",
  "Revenge",
  "Coming of Age",
  "Heist",
  "Space Exploration",
  "Family Dynamics",
];

const TONE_OPTIONS = [
  "Cerebral",
  "Suspenseful",
  "Dark",
  "Heartfelt",
  "Humorous",
  "Gritty",
  "Epic",
];

const PATTERN_OPTIONS = [
  "Plot Twist",
  "Non Linear",
  "Based on True Story",
  "Ensemble Cast",
];

const SUGGESTED_DIRECTORS = [
  "Christopher Nolan",
  "Denis Villeneuve",
  "S. S. Rajamouli",
  "Mani Ratnam",
  "Martin Scorsese",
  "Bong Joon-ho",
];

const SUGGESTED_ACTORS = [
  "Leonardo DiCaprio",
  "Cillian Murphy",
  "Irrfan Khan",
  "Fahadh Faasil",
  "Emma Stone",
  "Shah Rukh Khan",
];

function extractLabels(bucket, polarity = "positive") {
  const list = bucket?.[polarity];
  if (!Array.isArray(list)) return [];
  return list.map((item) => item?.label || item?.key || "").filter(Boolean);
}

function extractKeys(bucket, polarity = "positive") {
  const list = bucket?.[polarity];
  if (!Array.isArray(list)) return [];
  return list.map((item) => item?.key || "").filter(Boolean);
}

function toggleInList(list, value) {
  const lower = value.toLowerCase();
  const exists = list.some((v) => v.toLowerCase() === lower);
  return exists ? list.filter((v) => v.toLowerCase() !== lower) : [...list, value];
}

export default function PreferenceEditor({
  mode = "profile",
  onSaved,
  onSkip,
}) {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [statusMessage, setStatusMessage] = useState("");

  const [favGenres, setFavGenres] = useState([]);
  const [dislikedGenres, setDislikedGenres] = useState([]);
  const [languages, setLanguages] = useState([]);
  const [themes, setThemes] = useState([]);
  const [tones, setTones] = useState([]);
  const [patterns, setPatterns] = useState([]);
  const [directors, setDirectors] = useState([]);
  const [actors, setActors] = useState([]);
  const [directorInput, setDirectorInput] = useState("");
  const [actorInput, setActorInput] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    fetchPreferences({ signal: controller.signal })
      .then((prefs) => {
        if (controller.signal.aborted || !prefs) return;
        setFavGenres(extractLabels(prefs.genres, "positive"));
        setDislikedGenres(extractLabels(prefs.genres, "negative"));
        setLanguages(extractKeys(prefs.languages, "positive"));
        setThemes(extractLabels(prefs.themes, "positive"));
        setTones(extractLabels(prefs.tones, "positive"));
        setPatterns(extractLabels(prefs.storytelling_patterns, "positive"));
        setDirectors(extractLabels(prefs.directors, "positive"));
        setActors(extractLabels(prefs.actors, "positive"));
      })
      .catch((err) => {
        if (err?.name === "AbortError" || controller.signal.aborted) return;
        setError(err?.message || "Unable to load preferences.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, []);

  function handleFavGenreToggle(genre) {
    setFavGenres((prev) => toggleInList(prev, genre));
    setDislikedGenres((prev) => prev.filter((g) => g.toLowerCase() !== genre.toLowerCase()));
  }

  function handleDislikedGenreToggle(genre) {
    setDislikedGenres((prev) => toggleInList(prev, genre));
    setFavGenres((prev) => prev.filter((g) => g.toLowerCase() !== genre.toLowerCase()));
  }

  function addCustomItem(raw, setter, clearFn) {
    const trimmed = raw.trim();
    if (!trimmed) return;
    setter((prev) => (prev.some((v) => v.toLowerCase() === trimmed.toLowerCase()) ? prev : [...prev, trimmed]));
    clearFn("");
  }

  async function handleSave(event) {
    event.preventDefault();
    setSaving(true);
    setError("");
    setStatusMessage("");
    try {
      const saved = await savePreferences({
        genres: { positive: favGenres, negative: dislikedGenres },
        languages: {
          positive: languages.map((code) => ({
            key: code,
            label: LANGUAGE_OPTIONS.find((l) => l.key === code)?.label || code.toUpperCase(),
          })),
        },
        themes: { positive: themes },
        tones: { positive: tones },
        storytelling_patterns: { positive: patterns },
        directors: { positive: directors },
        actors: { positive: actors },
      });
      setStatusMessage("Taste preferences saved.");
      if (onSaved) onSaved(saved);
    } catch (err) {
      setError(err?.message || "Unable to save taste preferences.");
    } finally {
      setSaving(false);
    }
  }

  async function handleReset() {
    setSaving(true);
    setError("");
    setStatusMessage("");
    try {
      await resetPreferences();
      setFavGenres([]);
      setDislikedGenres([]);
      setLanguages([]);
      setThemes([]);
      setTones([]);
      setPatterns([]);
      setDirectors([]);
      setActors([]);
      setStatusMessage("Preferences reset.");
    } catch (err) {
      setError(err?.message || "Unable to reset preferences.");
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return (
      <div className="card stack">
        <p className="muted">Loading your taste preferences...</p>
      </div>
    );
  }

  return (
    <form className="card stack" onSubmit={handleSave} data-testid="preference-editor">
      <div>
        <h2>{mode === "onboarding" ? "Tell Us Your Movie Taste" : "Explicit Taste Preferences"}</h2>
        <p className="muted">
          Pick what you love (and what you want to avoid) to personalise CineMate right away.
          Your explicit picks stay separate from your automatic watch &amp; verdict profile.
        </p>
      </div>

      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}
      {statusMessage && (
        <div className="activity-status-msg" role="status">
          {statusMessage}
        </div>
      )}

      <div className="stack-xs">
        <strong>Favourite Genres</strong>
        <div className="genre-chips" role="group" aria-label="Favourite genres">
          {GENRE_OPTIONS.map((genre) => {
            const active = favGenres.some((g) => g.toLowerCase() === genre.toLowerCase());
            return (
              <button
                key={genre}
                type="button"
                className={`chip ${active ? "chip-active" : ""}`}
                onClick={() => handleFavGenreToggle(genre)}
              >
                {genre}
              </button>
            );
          })}
        </div>
      </div>

      <div className="stack-xs">
        <strong>Preferred Languages</strong>
        <div className="genre-chips" role="group" aria-label="Preferred languages">
          {LANGUAGE_OPTIONS.map((lang) => {
            const active = languages.includes(lang.key);
            return (
              <button
                key={lang.key}
                type="button"
                className={`chip ${active ? "chip-active" : ""}`}
                onClick={() => setLanguages((prev) => toggleInList(prev, lang.key))}
              >
                {lang.label}
              </button>
            );
          })}
        </div>
      </div>

      <div className="stack-xs">
        <strong>Preferred Themes &amp; Movie Styles</strong>
        <div className="genre-chips" role="group" aria-label="Preferred themes">
          {THEME_OPTIONS.map((item) => {
            const active = themes.some((t) => t.toLowerCase() === item.toLowerCase());
            return (
              <button
                key={item}
                type="button"
                className={`chip ${active ? "chip-active" : ""}`}
                onClick={() => setThemes((prev) => toggleInList(prev, item))}
              >
                {item}
              </button>
            );
          })}
          {TONE_OPTIONS.map((item) => {
            const active = tones.some((t) => t.toLowerCase() === item.toLowerCase());
            return (
              <button
                key={item}
                type="button"
                className={`chip ${active ? "chip-active" : ""}`}
                onClick={() => setTones((prev) => toggleInList(prev, item))}
              >
                {item}
              </button>
            );
          })}
          {PATTERN_OPTIONS.map((item) => {
            const active = patterns.some((p) => p.toLowerCase() === item.toLowerCase());
            return (
              <button
                key={item}
                type="button"
                className={`chip ${active ? "chip-active" : ""}`}
                onClick={() => setPatterns((prev) => toggleInList(prev, item))}
              >
                {item}
              </button>
            );
          })}
        </div>
      </div>

      <div className="stack-xs">
        <strong>Favourite Directors</strong>
        <div className="genre-chips" role="group" aria-label="Favourite directors">
          {Array.from(new Set([...SUGGESTED_DIRECTORS, ...directors])).map((dir) => {
            const active = directors.some((d) => d.toLowerCase() === dir.toLowerCase());
            return (
              <button
                key={dir}
                type="button"
                className={`chip ${active ? "chip-active" : ""}`}
                onClick={() => setDirectors((prev) => toggleInList(prev, dir))}
              >
                {dir}
              </button>
            );
          })}
        </div>
        <div className="inline-add-row">
          <input
            type="text"
            value={directorInput}
            onChange={(e) => setDirectorInput(e.target.value)}
            placeholder="Add another director..."
            aria-label="Add favourite director"
          />
          <button
            type="button"
            className="button button-secondary"
            onClick={() => addCustomItem(directorInput, setDirectors, setDirectorInput)}
          >
            Add
          </button>
        </div>
      </div>

      <div className="stack-xs">
        <strong>Favourite Actors</strong>
        <div className="genre-chips" role="group" aria-label="Favourite actors">
          {Array.from(new Set([...SUGGESTED_ACTORS, ...actors])).map((actor) => {
            const active = actors.some((a) => a.toLowerCase() === actor.toLowerCase());
            return (
              <button
                key={actor}
                type="button"
                className={`chip ${active ? "chip-active" : ""}`}
                onClick={() => setActors((prev) => toggleInList(prev, actor))}
              >
                {actor}
              </button>
            );
          })}
        </div>
        <div className="inline-add-row">
          <input
            type="text"
            value={actorInput}
            onChange={(e) => setActorInput(e.target.value)}
            placeholder="Add another actor..."
            aria-label="Add favourite actor"
          />
          <button
            type="button"
            className="button button-secondary"
            onClick={() => addCustomItem(actorInput, setActors, setActorInput)}
          >
            Add
          </button>
        </div>
      </div>

      <div className="stack-xs">
        <strong>Disliked Genres (Avoid in Recommendations)</strong>
        <div className="genre-chips" role="group" aria-label="Disliked genres">
          {GENRE_OPTIONS.map((genre) => {
            const active = dislikedGenres.some((g) => g.toLowerCase() === genre.toLowerCase());
            return (
              <button
                key={genre}
                type="button"
                className={`chip ${active ? "chip-danger" : ""}`}
                onClick={() => handleDislikedGenreToggle(genre)}
              >
                {genre}
              </button>
            );
          })}
        </div>
      </div>

      <div className="activity-btn-row">
        <button type="submit" className="button" disabled={saving}>
          {saving ? "Saving..." : "Save Preferences"}
        </button>
        {mode === "onboarding" && onSkip && (
          <button type="button" className="button button-secondary" disabled={saving} onClick={onSkip}>
            Skip for now
          </button>
        )}
        {mode === "profile" && (
          <button type="button" className="button button-secondary" disabled={saving} onClick={handleReset}>
            Reset Preferences
          </button>
        )}
      </div>
    </form>
  );
}
