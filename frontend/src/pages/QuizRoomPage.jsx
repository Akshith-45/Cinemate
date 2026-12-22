import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import QuizResultScreen from "../components/QuizResultScreen";
import {
  advanceQuizRound,
  cancelQuizRoom,
  fetchQuizRoom,
  joinQuizRoom,
  rematchQuizRoom,
  startQuizRoom,
  submitQuizAnswer,
} from "../api/quizApi";
import { useAuth } from "../context/AuthContext";

export default function QuizRoomPage() {
  const { roomId } = useParams();
  const navigate = useNavigate();
  const { user } = useAuth();
  const [room, setRoom] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [actionError, setActionError] = useState("");
  const [busy, setBusy] = useState(false);
  const [secondsLeft, setSecondsLeft] = useState(0);
  const reviewSectionRef = useRef(null);

  const loadRoom = useCallback(
    async (signal) => {
      try {
        const res = await fetchQuizRoom(roomId, { signal });
        if (!signal?.aborted) {
          setRoom(res.room || null);
          setError("");
        }
      } catch (err) {
        if (err?.name !== "AbortError" && !signal?.aborted) {
          setError(err?.message || "Unable to load battle room.");
        }
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [roomId]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadRoom(controller.signal);
    return () => controller.abort();
  }, [loadRoom]);

  // Poll every 2s while room is in lobby or active
  useEffect(() => {
    if (!room || room.status === "completed" || room.status === "cancelled") return;
    const interval = setInterval(() => {
      loadRoom();
    }, 2000);
    return () => clearInterval(interval);
  }, [room, loadRoom]);

  // Live countdown timer for active round
  useEffect(() => {
    if (!room || room.status !== "active" || !room.round_ends_at) {
      setSecondsLeft(0);
      return;
    }
    const updateTimer = () => {
      const ms = new Date(room.round_ends_at).getTime() - Date.now();
      setSecondsLeft(Math.max(0, Math.ceil(ms / 1000)));
    };
    updateTimer();
    const timer = setInterval(updateTimer, 500);
    return () => clearInterval(timer);
  }, [room?.status, room?.round_ends_at]);

  async function handleJoin() {
    setBusy(true);
    setActionError("");
    try {
      const res = await joinQuizRoom(roomId);
      setRoom(res.room);
    } catch (err) {
      setActionError(err?.message || "Unable to join room.");
    } finally {
      setBusy(false);
    }
  }

  async function handleStart() {
    setBusy(true);
    setActionError("");
    try {
      const res = await startQuizRoom(roomId);
      setRoom(res.room);
    } catch (err) {
      setActionError(err?.message || "Unable to start battle.");
    } finally {
      setBusy(false);
    }
  }

  async function handleAnswer(selectedIndex) {
    if (!room?.current_question || room.has_answered_current || busy) return;
    setBusy(true);
    setActionError("");
    try {
      const res = await submitQuizAnswer(roomId, {
        roundIndex: room.current_question.round_index,
        selectedIndex,
      });
      setRoom(res.room);
    } catch (err) {
      setActionError(err?.message || "Unable to submit answer.");
    } finally {
      setBusy(false);
    }
  }

  async function handleAdvance() {
    setBusy(true);
    setActionError("");
    try {
      const res = await advanceQuizRound(roomId);
      setRoom(res.room);
    } catch (err) {
      setActionError(err?.message || "Unable to advance round.");
    } finally {
      setBusy(false);
    }
  }

  async function handleCancel() {
    setBusy(true);
    setActionError("");
    try {
      const res = await cancelQuizRoom(roomId);
      setRoom(res.room);
    } catch (err) {
      setActionError(err?.message || "Unable to cancel battle.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRematch() {
    setBusy(true);
    setActionError("");
    try {
      const res = await rematchQuizRoom(roomId);
      if (res?.room?.id) {
        navigate(`/battles/${res.room.id}`);
      }
    } catch (err) {
      setActionError(err?.message || "Unable to start rematch.");
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return (
      <div className="card">
        <p className="muted">Entering Movie Battle room...</p>
      </div>
    );
  }

  if (error || !room) {
    return (
      <div className="stack">
        <Link to="/battles" className="cm-back-link">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <line x1="19" y1="12" x2="5" y2="12" />
            <polyline points="12 19 5 12 12 5" />
          </svg>
          <span>Back to Movie Battles</span>
        </Link>
        <div className="alert alert-error section-error" role="alert">
          <span>{error || "Quiz room not found."}</span>
          <button type="button" className="button button-secondary" onClick={() => loadRoom()}>
            Retry
          </button>
        </div>
      </div>
    );
  }

  const isJoined = (room.participants || []).some((p) => p.user_id === user?.id);

  return (
    <div className="stack-lg">
      <div className="page-header">
        <div>
          <Link to="/battles" className="cm-back-link">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <line x1="19" y1="12" x2="5" y2="12" />
              <polyline points="12 19 5 12 12 5" />
            </svg>
            <span>Back to Movie Battles</span>
          </Link>
          <h1 style={{ marginTop: "0.35rem" }}>
            {room.selected_movies.map((m) => m.title).join(" + ")}
          </h1>
          <p className="muted">
            Room Code: <strong>{room.room_code}</strong> &middot; {room.question_count} Questions &middot;{" "}
            {room.round_duration_seconds}s per round
          </p>
        </div>
        <span className="badge">{room.status}</span>
      </div>

      {actionError && (
        <div className="alert alert-error" role="alert">
          {actionError}
        </div>
      )}

      {room.status === "lobby" && (
        <section className="card stack">
          <h2 style={{ margin: 0 }}>Battle Lobby</h2>
          <p className="muted">
            Share room code <strong>{room.room_code}</strong> with invited friends. When ready, the host can start the match.
          </p>
          <div className="row-actions">
            {!isJoined && (
              <button type="button" className="button" disabled={busy} onClick={handleJoin}>
                {busy ? "Joining..." : "Accept Invite & Join"}
              </button>
            )}
            {room.is_host && (
              <>
                <button type="button" className="button" disabled={busy} onClick={handleStart}>
                  {busy ? "Starting..." : "Start Battle"}
                </button>
                <button type="button" className="button button-secondary" disabled={busy} onClick={handleCancel}>
                  Cancel Room
                </button>
              </>
            )}
          </div>
        </section>
      )}

      {room.status === "active" && room.current_question && (
        <section className="card stack" data-testid="active-quiz-round">
          <div className="section-header">
            <span className="wrapped-kicker">
              Round {room.current_round_index + 1} / {room.question_count} &middot;{" "}
              {room.current_question.difficulty}
            </span>
            <strong aria-live="polite">Time left: {secondsLeft}s</strong>
          </div>

          <h2 style={{ margin: 0 }}>{room.current_question.question_text}</h2>

          <div className="quiz-options-grid">
            {room.current_question.options.map((opt, idx) => (
              <button
                key={idx}
                type="button"
                className="card quiz-option-btn"
                disabled={room.has_answered_current || busy || secondsLeft === 0}
                onClick={() => handleAnswer(idx)}
              >
                <span className="badge">{String.fromCharCode(65 + idx)}</span>
                <span>{opt}</span>
              </button>
            ))}
          </div>

          {room.has_answered_current && (
            <p className="muted" role="status">
              Answer locked in! Waiting for other players or timer...
            </p>
          )}

          {(room.is_host || secondsLeft === 0) && (
            <div>
              <button
                type="button"
                className="button button-secondary"
                disabled={busy}
                onClick={handleAdvance}
              >
                Next Round
              </button>
            </div>
          )}
        </section>
      )}

      <section className="card stack-sm">
        <h2 style={{ margin: 0 }}>Scoreboard</h2>
        <div className="stack-xs">
          {room.participants.map((p, idx) => (
            <div
              key={p.user_id}
              className={`card leaderboard-row ${p.user_id === user?.id ? "leaderboard-self" : ""}`}
            >
              <div>
                <strong>#{idx + 1}</strong>{" "}
                <span>{p.username ? `@${p.username}` : p.display_name || "Player"}</span>
              </div>
              <div>
                <strong>{p.score} pts</strong>{" "}
                <span className="muted" style={{ fontSize: "0.82rem" }}>
                  ({p.correct_count} correct)
                </span>
              </div>
            </div>
          ))}
        </div>
      </section>

      {room.status === "cancelled" && (
        <section className="card stack">
          <h2 style={{ margin: 0 }}>Battle Cancelled</h2>
          <p className="muted">
            {room.cancel_reason === "expired"
              ? "This lobby expired after inactivity."
              : "This battle was cancelled by the host."}
          </p>
          <div>
            <button type="button" className="button" disabled={busy} onClick={handleRematch}>
              {busy ? "Creating Rematch..." : "Start Rematch"}
            </button>
          </div>
        </section>
      )}

      {room.status === "completed" && (
        <QuizResultScreen
          room={room}
          currentUserId={user?.id}
          busy={busy}
          onNextMatch={handleRematch}
          onReviewAnswers={() => {
            reviewSectionRef.current?.scrollIntoView({ behavior: "smooth" });
          }}
        />
      )}

      {room.status === "completed" && room.match_review && (
        <section id="match-review-section" ref={reviewSectionRef} className="stack-sm">
          <div className="section-header">
            <h2 style={{ margin: 0 }}>Match Review &amp; Explanations</h2>
            <button type="button" className="button" disabled={busy} onClick={handleRematch}>
              {busy ? "Creating Rematch..." : "Rematch"}
            </button>
          </div>
          {room.match_review.map((item) => (
            <article key={item.question_id} className="card stack-xs">
              <div className="collection-card-top">
                <strong>
                  Q{item.round_index + 1}: {item.question_text}
                </strong>
                <span className="badge">{item.difficulty}</span>
              </div>
              <p style={{ margin: 0 }}>
                <strong>Correct Answer:</strong> {item.options[item.correct_index]}
              </p>
              {item.my_answer && (
                <p className="muted" style={{ margin: 0 }}>
                  Your Answer: {item.options[item.my_answer.selected_index]} (
                  {item.my_answer.is_correct ? `+${item.my_answer.points_earned} pts` : "Incorrect"})
                </p>
              )}
              <p className="muted" style={{ margin: 0, fontSize: "0.88rem" }}>
                {item.explanation}
              </p>
            </article>
          ))}
        </section>
      )}
    </div>
  );
}
