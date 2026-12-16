import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getTmdbImageUrl, searchMovies } from "../api/movieApi";
import { createQuizRoom, fetchMyQuizRooms, joinQuizByCode } from "../api/quizApi";
import { fetchUserFollowing } from "../api/socialApi";
import { useAuth } from "../context/AuthContext";

export default function QuizLobbyPage() {
  const { user } = useAuth();
  const navigate = useNavigate();

  const [rooms, setRooms] = useState([]);
  const [roomsLoading, setRoomsLoading] = useState(true);
  const [roomsError, setRoomsError] = useState("");

  const [roomCodeInput, setRoomCodeInput] = useState("");
  const [joiningCode, setJoiningCode] = useState(false);

  // Quiz builder state
  const [movieQuery, setMovieQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [movieResults, setMovieResults] = useState([]);
  const [searchingMovies, setSearchingMovies] = useState(false);
  const [selectedMovies, setSelectedMovies] = useState([]);

  const [questionCount, setQuestionCount] = useState(5);
  const [roundDuration, setRoundDuration] = useState(25);
  const [difficulty, setDifficulty] = useState("mixed");

  const [friends, setFriends] = useState([]);
  const [invitedIds, setInvitedIds] = useState([]);
  const [creating, setCreating] = useState(false);
  const [builderError, setBuilderError] = useState("");

  const loadRooms = useCallback(async (signal) => {
    setRoomsLoading(true);
    setRoomsError("");
    try {
      const res = await fetchMyQuizRooms({ page: 1, limit: 20 }, { signal });
      if (!signal?.aborted) setRooms(res.items || []);
    } catch (err) {
      if (err?.name !== "AbortError" && !signal?.aborted) {
        setRoomsError(err?.message || "Unable to load your Movie Battles.");
      }
    } finally {
      if (!signal?.aborted) setRoomsLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    loadRooms(controller.signal);
    if (user?.id) {
      fetchUserFollowing(user.id, { page: 1, limit: 30 }, { signal: controller.signal })
        .then((res) => {
          if (!controller.signal.aborted) setFriends(res.items || []);
        })
        .catch(() => {});
    }
    return () => controller.abort();
  }, [loadRooms, user?.id]);

  useEffect(() => {
    const t = setTimeout(() => setDebouncedQuery(movieQuery.trim()), 300);
    return () => clearTimeout(t);
  }, [movieQuery]);

  useEffect(() => {
    if (!debouncedQuery) {
      setMovieResults([]);
      return;
    }
    const controller = new AbortController();
    setSearchingMovies(true);
    searchMovies({ query: debouncedQuery, page: 1 }, { signal: controller.signal })
      .then((res) => {
        if (!controller.signal.aborted) {
          setMovieResults((res?.data?.results || res?.results || []).slice(0, 8));
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setMovieResults([]);
      })
      .finally(() => {
        if (!controller.signal.aborted) setSearchingMovies(false);
      });
    return () => controller.abort();
  }, [debouncedQuery]);

  function handleAddMovie(movie) {
    if (selectedMovies.some((m) => Number(m.tmdb_id) === Number(movie.id))) return;
    if (selectedMovies.length >= 5) {
      setBuilderError("You can select up to 5 movies per battle.");
      return;
    }
    setBuilderError("");
    const releaseYear = movie.release_date ? Number(movie.release_date.slice(0, 4)) || null : null;
    setSelectedMovies((prev) => [
      ...prev,
      {
        tmdb_id: Number(movie.id),
        media_type: "movie",
        title: movie.title || "Untitled",
        release_year: releaseYear,
        poster_path: movie.poster_path || null,
      },
    ]);
    setMovieQuery("");
    setDebouncedQuery("");
    setMovieResults([]);
  }

  function handleRemoveMovie(tmdbId) {
    setSelectedMovies((prev) => prev.filter((m) => Number(m.tmdb_id) !== Number(tmdbId)));
  }

  function toggleInvite(friendId) {
    setInvitedIds((prev) =>
      prev.includes(friendId) ? prev.filter((id) => id !== friendId) : [...prev, friendId]
    );
  }

  async function handleCreateBattle(event) {
    event.preventDefault();
    if (selectedMovies.length === 0) {
      setBuilderError("Select at least 1 movie before creating a battle.");
      return;
    }
    setCreating(true);
    setBuilderError("");
    try {
      const res = await createQuizRoom({
        selected_movies: selectedMovies,
        question_count: Number(questionCount),
        round_duration_seconds: Number(roundDuration),
        difficulty,
        invited_user_ids: invitedIds,
      });
      navigate(`/battles/${res.room.id}`);
    } catch (err) {
      setBuilderError(err?.message || "Unable to create quiz room.");
    } finally {
      setCreating(false);
    }
  }

  async function handleJoinByCode(event) {
    event.preventDefault();
    if (!roomCodeInput.trim()) return;
    setJoiningCode(true);
    setRoomsError("");
    try {
      const res = await joinQuizByCode(roomCodeInput.trim().toUpperCase());
      navigate(`/battles/${res.room.id}`);
    } catch (err) {
      setRoomsError(err?.message || "Invalid room code.");
    } finally {
      setJoiningCode(false);
    }
  }

  return (
    <div className="stack-lg">
      <div className="page-header">
        <div>
          <h1>CineMate Movie Battles</h1>
          <p className="muted">
            Pick movies, invite friends, and compete in timed movie-specific rounds.
          </p>
        </div>

        <form className="inline-add-row" onSubmit={handleJoinByCode}>
          <input
            type="text"
            value={roomCodeInput}
            onChange={(e) => setRoomCodeInput(e.target.value.toUpperCase())}
            placeholder="Enter 6-char room code"
            maxLength={6}
            aria-label="Room code"
          />
          <button type="submit" className="button button-secondary" disabled={joiningCode}>
            {joiningCode ? "Joining..." : "Join Room"}
          </button>
        </form>
      </div>

      <section className="card stack">
        <h2 style={{ margin: 0 }}>Create a Battle Room</h2>

        {builderError && (
          <div className="alert alert-error" role="alert">
            {builderError}
          </div>
        )}

        <div className="stack-xs">
          <label className="stack-xs">
            <span>Search Movies ({selectedMovies.length}/5 selected)</span>
            <input
              type="search"
              value={movieQuery}
              onChange={(e) => setMovieQuery(e.target.value)}
              placeholder="Search TMDB movies (e.g. Inception, Interstellar)..."
              aria-label="Search movies for quiz"
            />
          </label>

          {searchingMovies && <span className="muted">Searching movies...</span>}
          {movieResults.length > 0 && (
            <div className="people-search-grid">
              {movieResults.map((m) => {
                const thumb = getTmdbImageUrl(m.poster_path, "w92");
                const yr = m.release_date ? m.release_date.slice(0, 4) : "";
                return (
                  <button
                    key={m.id}
                    type="button"
                    className="card person-search-card"
                    onClick={() => handleAddMovie(m)}
                  >
                    {thumb ? (
                      <img src={thumb} alt={m.title} className="collection-item-thumb" />
                    ) : (
                      <div className="collection-item-thumb movie-poster-fallback">N/A</div>
                    )}
                    <div style={{ textAlign: "left" }}>
                      <strong>{m.title}</strong>
                      {yr && <div className="muted" style={{ fontSize: "0.8rem" }}>{yr}</div>}
                    </div>
                  </button>
                );
              })}
            </div>
          )}

          {selectedMovies.length > 0 && (
            <div className="stack-xs">
              <strong>Selected Movies ({selectedMovies.length})</strong>
              <div className="row-actions">
                {selectedMovies.map((m) => (
                  <div key={m.tmdb_id} className="card selected-movie-chip">
                    <span>
                      {m.title}
                      {m.release_year ? ` (${m.release_year})` : ""}
                    </span>
                    <button
                      type="button"
                      className="button button-secondary"
                      aria-label={`Remove ${m.title}`}
                      onClick={() => handleRemoveMovie(m.tmdb_id)}
                    >
                      &times;
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        <form className="stack" onSubmit={handleCreateBattle}>
          <div className="battle-config-grid">
            <label className="stack-xs">
              <span>Questions</span>
              <select value={questionCount} onChange={(e) => setQuestionCount(Number(e.target.value))}>
                <option value={3}>3 Questions</option>
                <option value={5}>5 Questions</option>
                <option value={8}>8 Questions</option>
                <option value={10}>10 Questions</option>
              </select>
            </label>

            <label className="stack-xs">
              <span>Round Timer</span>
              <select value={roundDuration} onChange={(e) => setRoundDuration(Number(e.target.value))}>
                <option value={15}>15 seconds</option>
                <option value={25}>25 seconds</option>
                <option value={40}>40 seconds</option>
                <option value={60}>60 seconds</option>
              </select>
            </label>

            <label className="stack-xs">
              <span>Difficulty</span>
              <select value={difficulty} onChange={(e) => setDifficulty(e.target.value)}>
                <option value="mixed">Mixed (Medium–Expert)</option>
                <option value="medium">Medium</option>
                <option value="hard">Hard</option>
                <option value="expert">Expert</option>
              </select>
            </label>
          </div>

          {friends.length > 0 && (
            <div className="stack-xs">
              <span>Invite Friends ({invitedIds.length} selected)</span>
              <div className="chip-row">
                {friends.map((f) => {
                  const active = invitedIds.includes(f.id);
                  return (
                    <button
                      key={f.id}
                      type="button"
                      className={`pill ${active ? "pill-active" : ""}`}
                      onClick={() => toggleInvite(f.id)}
                    >
                      {f.username ? `@${f.username}` : f.display_name}
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          <div>
            <button type="submit" className="button" disabled={creating}>
              {creating ? "Generating Questions & Creating Room..." : "Create Battle Room"}
            </button>
          </div>
        </form>
      </section>

      <section className="stack-sm">
        <h2 style={{ margin: 0 }}>Your Battles &amp; Match History</h2>
        {roomsError && (
          <div className="alert alert-error section-error" role="alert">
            <span>{roomsError}</span>
            <button type="button" className="button button-secondary" onClick={() => loadRooms()}>
              Retry
            </button>
          </div>
        )}

        {roomsLoading ? (
          <div className="card">
            <p className="muted">Loading battle rooms...</p>
          </div>
        ) : rooms.length === 0 ? (
          <div className="card empty-state">
            <p className="muted">No movie battles yet. Create a room above or join with a code!</p>
          </div>
        ) : (
          <div className="collections-grid">
            {rooms.map((r) => (
              <Link key={r.id} to={`/battles/${r.id}`} className="card collection-card">
                <div className="collection-card-top">
                  <strong>{r.selected_movies.map((m) => m.title).join(", ")}</strong>
                  <span className="badge">{r.status}</span>
                </div>
                <div className="muted" style={{ fontSize: "0.84rem" }}>
                  Code: <strong>{r.room_code}</strong> &middot; {r.question_count} questions &middot;{" "}
                  {r.participants.length} player{r.participants.length === 1 ? "" : "s"}
                </div>
              </Link>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
