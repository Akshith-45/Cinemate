import { memo, useState } from "react";

function PollMessageCard({ poll, onVote }) {
  const [votingOptionId, setVotingOptionId] = useState("");
  const [error, setError] = useState("");

  if (!poll) return null;
  const totalVotes = Number(poll.total_votes || 0);
  const hasVoted = Boolean(poll.my_vote_option_id);
  const canVote = !poll.is_closed && (!hasVoted || poll.allow_vote_change);

  async function handleVote(optionId) {
    if (!canVote || votingOptionId) return;
    setError("");
    setVotingOptionId(optionId);
    try {
      await onVote?.(poll.id, optionId);
    } catch (err) {
      setError(err?.message || "Failed to submit vote.");
    } finally {
      setVotingOptionId("");
    }
  }

  return (
    <div className="cm-poll-card" data-testid={`poll-card-${poll.id}`}>
      <div className="cm-poll-header">
        <strong className="cm-poll-question">{poll.question}</strong>
        <span className="cm-poll-badge">{poll.is_closed ? "Closed" : "Poll"}</span>
      </div>

      <div className="cm-poll-options">
        {(poll.options || []).map((opt) => {
          const count = Number(opt.vote_count || 0);
          const pct = totalVotes > 0 ? Math.round((count / totalVotes) * 100) : 0;
          const isSelected = String(poll.my_vote_option_id) === String(opt.id);
          return (
            <button
              key={opt.id}
              type="button"
              className={`cm-poll-option ${isSelected ? "is-selected" : ""}`}
              disabled={!canVote || Boolean(votingOptionId)}
              onClick={() => handleVote(opt.id)}
            >
              <span className="cm-poll-bar" style={{ width: `${pct}%` }} aria-hidden="true" />
              <span className="cm-poll-opt-text">
                {isSelected ? "✓ " : ""}
                {opt.text}
              </span>
              <span className="cm-poll-opt-count">
                {count} ({pct}%)
              </span>
            </button>
          );
        })}
      </div>

      <div className="cm-poll-footer">
        <span>{totalVotes} {totalVotes === 1 ? "vote" : "votes"}</span>
        <span>{poll.allow_vote_change ? "Vote changes allowed" : "Single vote"}</span>
      </div>
      {error && <span className="cm-inline-error">{error}</span>}
    </div>
  );
}

export default memo(PollMessageCard);
