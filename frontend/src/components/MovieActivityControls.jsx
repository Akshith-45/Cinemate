import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  addToWatchlist,
  fetchMediaActivity,
  likeMedia,
  markMediaWatched,
  removeFromWatchlist,
  removeMediaWatched,
  rewatchMedia,
  unlikeMedia,
} from "../api/activityApi";
import { useOptionalAuth } from "../context/AuthContext";

export default function MovieActivityControls({
  tmdbId,
  mediaType = "movie",
  isUpcoming = false,
  releaseDateLabel = "",
  onOpenAddToCollection = null,
  onOpenShare = null,
}) {
  const { isAuthenticated } = useOptionalAuth();
  const [activity, setActivity] = useState(null);
  const [loading, setLoading] = useState(false);
  const [busyAction, setBusyAction] = useState("");
  const [error, setError] = useState("");
  const [feedbackMessage, setFeedbackMessage] = useState("");

  const loadActivity = useCallback(
    async (signal) => {
      if (!isAuthenticated || !tmdbId) {
        setActivity(null);
        return;
      }
      setLoading(true);
      setError("");
      try {
        const state = await fetchMediaActivity(tmdbId, mediaType, { signal });
        if (!signal?.aborted) {
          setActivity(state);
        }
      } catch (err) {
        if (err?.name === "AbortError" || err?.code === "REQUEST_ABORTED" || signal?.aborted) return;
        setError(err?.message || "Unable to load your activity for this title.");
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [isAuthenticated, tmdbId, mediaType]
  );

  useEffect(() => {
    const controller = new AbortController();
    setFeedbackMessage("");
    loadActivity(controller.signal);
    return () => controller.abort();
  }, [loadActivity]);

  const runAction = useCallback(
    async (actionKey, fn, successLabel) => {
      if (busyAction) return;
      setBusyAction(actionKey);
      setError("");
      setFeedbackMessage("");
      try {
        const updated = await fn();
        setActivity(updated);
        setFeedbackMessage(successLabel);
      } catch (err) {
        setError(err?.message || "Unable to update activity.");
      } finally {
        setBusyAction("");
      }
    },
    [busyAction]
  );

  if (!isAuthenticated) {
    return (
      <div className="activity-controls-box" data-testid="activity-signin-prompt">
        <p className="muted">
          <Link to="/login" className="nav-link">
            Sign in
          </Link>{" "}
          to mark as watched, add to your watchlist, log rewatches, or rate this title.
        </p>
      </div>
    );
  }

  const watched = Boolean(activity?.watched);
  const watchCount = Number(activity?.watch_count || 0);
  const inWatchlist = Boolean(activity?.in_watchlist);
  const liked = Boolean(activity?.liked);

  return (
    <div className="activity-controls-box stack-sm" data-testid="movie-activity-controls">
      <div className="activity-btn-row">
        <button
          type="button"
          className={`button ${watched ? "button-active" : "button-secondary"}`}
          disabled={loading || Boolean(busyAction) || isUpcoming}
          title={isUpcoming ? "Upcoming titles cannot be marked as watched before release." : undefined}
          onClick={() =>
            runAction(
              "watched",
              () =>
                watched
                  ? removeMediaWatched(tmdbId, mediaType)
                  : markMediaWatched(tmdbId, mediaType),
              watched ? "Removed watched status." : "Marked as watched."
            )
          }
        >
          {watched ? `Watched${watchCount > 1 ? ` (${watchCount}x)` : ""}` : "Mark Watched"}
        </button>

        <button
          type="button"
          className="button button-secondary"
          disabled={loading || Boolean(busyAction) || isUpcoming}
          title={isUpcoming ? "Upcoming titles cannot be logged as rewatched before release." : undefined}
          onClick={() =>
            runAction(
              "rewatch",
              () => rewatchMedia(tmdbId, mediaType),
              "Rewatch logged."
            )
          }
        >
          + Rewatch
        </button>

        <button
          type="button"
          className={`button ${inWatchlist ? "button-active" : "button-secondary"}`}
          disabled={loading || Boolean(busyAction)}
          onClick={() =>
            runAction(
              "watchlist",
              () =>
                inWatchlist
                  ? removeFromWatchlist(tmdbId, mediaType)
                  : addToWatchlist(tmdbId, mediaType),
              inWatchlist ? "Removed from watchlist." : "Added to watchlist."
            )
          }
        >
          {inWatchlist ? "In Watchlist" : "+ Watchlist"}
        </button>

        <button
          type="button"
          className={`button ${liked ? "button-active" : "button-secondary"}`}
          disabled={loading || Boolean(busyAction)}
          onClick={() =>
            runAction(
              "like",
              () => (liked ? unlikeMedia(tmdbId, mediaType) : likeMedia(tmdbId, mediaType)),
              liked ? "Like removed." : "Liked title."
            )
          }
        >
          {liked ? "Liked" : "Like"}
        </button>

        {onOpenAddToCollection && (
          <button
            type="button"
            className="button button-secondary"
            onClick={onOpenAddToCollection}
          >
            + Collection
          </button>
        )}

        {onOpenShare && (
          <button
            type="button"
            className="button button-secondary"
            onClick={onOpenShare}
          >
            Share
          </button>
        )}
      </div>

      {isUpcoming && (
        <p className="muted" style={{ fontSize: "0.84rem", margin: 0 }}>
          Upcoming title{releaseDateLabel ? ` (${releaseDateLabel})` : ""} &mdash; available to mark as watched or review after release. You can still add it to your Watchlist or Collections.
        </p>
      )}

      {feedbackMessage && (
        <p className="activity-status-msg" role="status">
          {feedbackMessage}
        </p>
      )}
      {error && (
        <p className="text-error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
