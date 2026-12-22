import { useState } from "react";
import { Link } from "react-router-dom";

export const VICTORY_QUOTE =
  "YOU DEFEATED THE LARPER. THE LARPER HAS BEEN NEUTRALIZED. YOU CAUGHT BRO LARPING IN 4K.";
export const DEFEAT_QUOTE =
  "IT'S OK, KEEP GOING: THE MORE YOU LARP, THE LESS YOU LARP.";

function getOutcome(participants, currentUserId) {
  if (!Array.isArray(participants) || participants.length === 0) {
    return { status: "draw", myParticipant: null, opponent: null, myRank: 1 };
  }
  const sorted = [...participants].sort((a, b) => (b.score || 0) - (a.score || 0));
  const myIndex = sorted.findIndex((p) => p.user_id === currentUserId);
  const myParticipant = myIndex >= 0 ? sorted[myIndex] : sorted[0];
  const myScore = Number(myParticipant?.score || 0);
  const topScore = Number(sorted[0]?.score || 0);
  const tiedAtTop = sorted.filter((p) => Number(p.score || 0) === topScore).length > 1;
  const opponent = sorted.find((p) => p.user_id !== myParticipant?.user_id) || null;

  if (sorted.length === 1) {
    return { status: "victory", myParticipant, opponent: null, myRank: 1 };
  }
  if (myScore === topScore && tiedAtTop) {
    return { status: "draw", myParticipant, opponent, myRank: myIndex + 1 };
  }
  if (myScore === topScore) {
    return { status: "victory", myParticipant, opponent, myRank: 1 };
  }
  return { status: "defeat", myParticipant, opponent, myRank: myIndex + 1 };
}

function formatName(player, fallback = "RIVAL") {
  if (!player) return fallback;
  return player.username ? `@${player.username}` : player.display_name || fallback;
}

export default function QuizResultScreen({
  room,
  currentUserId,
  busy,
  onNextMatch,
  onReviewAnswers,
}) {
  const [copied, setCopied] = useState(false);
  const participants = room?.participants || [];
  const { status, myParticipant, opponent, myRank } = getOutcome(participants, currentUserId);

  const questionCount = Number(room?.question_count || room?.match_review?.length || 0);
  const correctCount = Number(myParticipant?.correct_count || 0);
  const accuracy = questionCount > 0 ? Math.round((correctCount / questionCount) * 100) : 0;
  const xpEarned = Number(myParticipant?.xp_earned ?? myParticipant?.score ?? 0);
  const streakValue = Number(myParticipant?.streak ?? (status === "victory" ? 1 : 0));
  const opponentLabel = formatName(opponent, "SOLO RUN");
  const rankLabel =
    myParticipant?.rank_title ||
    (status === "victory" ? "MOGGER" : status === "draw" ? "EVEN MATCH" : `#${myRank}`);

  async function handleShare() {
    const shareText = `CineMate Movie Battle (${room?.room_code || "MATCH"}): ${
      status === "victory"
        ? `Victory over ${opponentLabel}!`
        : status === "draw"
        ? `Draw against ${opponentLabel}!`
        : `Battled ${opponentLabel}!`
    } Score: ${xpEarned} XP · ${accuracy}% accuracy.`;
    try {
      if (navigator?.clipboard?.writeText) {
        await navigator.clipboard.writeText(shareText);
        setCopied(true);
        window.setTimeout(() => setCopied(false), 2500);
      }
    } catch {
      setCopied(false);
    }
  }

  return (
    <section
      className={`cm-battle-result cm-battle-result--${status}`}
      data-testid={`quiz-result-${status}`}
      aria-label={`Match ${status}`}
    >
      <div className="cm-battle-result-topbar">
        <Link to="/battles" className="nav-link">
          &larr; QUIZ {room?.room_code ? `#${room.room_code}` : "BATTLE"}
        </Link>
        <span>
          {correctCount}/{questionCount} CORRECT
        </span>
      </div>

      <span className="cm-battle-badge">
        <span aria-hidden="true">&bull;</span>
        {status === "victory" ? "VICTORY" : status === "defeat" ? "DEFEAT" : "DRAW"}
      </span>

      <div className="cm-battle-emblem" aria-hidden="true">
        {status === "victory" && (
          <svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M2 18h20L20 7l-5 4-3-6-3 6-5-4-2 11z" />
            <path d="M4 21h16" />
          </svg>
        )}
        {status === "defeat" && (
          <svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
            <path d="M12 8l-2 4h4l-2 4" />
          </svg>
        )}
        {status === "draw" && (
          <svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M12 3v18" />
            <path d="M5 7h14" />
            <path d="M3 14l2-7 2 7a2 2 0 0 1-4 0z" />
            <path d="M17 14l2-7 2 7a2 2 0 0 1-4 0z" />
          </svg>
        )}
      </div>

      {status === "victory" && (
        <>
          <h2 className="cm-battle-headline">
            {opponent ? (
              <>
                YOU MOGGED OPPONENT{" "}
                <span className="cm-battle-opponent">{opponentLabel}</span>!
              </>
            ) : (
              "YOU CLEARED THE BATTLE!"
            )}
          </h2>
          <div className="cm-battle-quip" data-testid="quiz-victory-quote">
            {VICTORY_QUOTE}
          </div>
        </>
      )}

      {status === "defeat" && (
        <>
          <h2 className="cm-battle-headline">
            YOU GOT MOGGED BY OPPONENT{" "}
            <span className="cm-battle-opponent">{opponentLabel}</span>
          </h2>
          <div className="cm-battle-quip" data-testid="quiz-defeat-quote">
            {DEFEAT_QUOTE}
          </div>
        </>
      )}

      {status === "draw" && (
        <>
          <h2 className="cm-battle-headline">
            DEADLOCKED WITH OPPONENT{" "}
            <span className="cm-battle-opponent">{opponentLabel}</span>
          </h2>
          <div className="cm-battle-quip">
            SAME SCORE, ZERO CHILL — SETTLE IT IN THE REMATCH
          </div>
        </>
      )}

      <div className="cm-battle-stats-bar">
        <div className="cm-battle-stat cm-battle-stat-xp">
          <span>XP</span>
          <strong>+{xpEarned.toLocaleString()} XP</strong>
        </div>
        <div className="cm-battle-stat">
          <span>Streak</span>
          <strong>{status === "defeat" ? "RESET" : streakValue}</strong>
        </div>
        <div className="cm-battle-stat">
          <span>Accuracy</span>
          <strong>{accuracy}%</strong>
        </div>
        <div className="cm-battle-stat">
          <span>Rank</span>
          <strong>{rankLabel}</strong>
        </div>
      </div>

      <div className="cm-battle-actions">
        <button
          type="button"
          className="cm-battle-cta-primary"
          disabled={busy}
          onClick={onNextMatch}
        >
          {busy
            ? "Creating Match..."
            : status === "victory"
            ? "NEXT MATCH"
            : status === "defeat"
            ? "TRY AGAIN"
            : "REMATCH"}
        </button>

        {status === "victory" ? (
          <button
            type="button"
            className="cm-battle-cta-secondary"
            onClick={handleShare}
          >
            {copied ? "RESULTS COPIED!" : "SHARE RESULTS"}
          </button>
        ) : (
          <button
            type="button"
            className="cm-battle-cta-secondary"
            onClick={onReviewAnswers}
          >
            REVIEW ANSWERS
          </button>
        )}
      </div>
    </section>
  );
}
