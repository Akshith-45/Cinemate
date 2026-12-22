import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { fetchSocialFeed } from "../api/feedApi";
import { getTmdbImageUrl } from "../api/movieApi";
import ReviewCommentsModal from "../components/ReviewCommentsModal";
import VerdictBadge from "../components/VerdictBadge";
import { formatNumericDate } from "../utils/dateFormat";

function formatRelativeTime(iso) {
  if (!iso) return "";
  const ts = new Date(iso).getTime();
  if (!Number.isFinite(ts)) return "";
  const diffSec = Math.max(0, Math.floor((Date.now() - ts) / 1000));
  if (diffSec < 60) return "just now";
  const mins = Math.floor(diffSec / 60);
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  if (days < 7) return `${days}d ago`;
  return formatNumericDate(iso, "");
}

function activityLabel(entry) {
  switch (entry.activity_type) {
    case "watched":
      return "watched";
    case "rewatched":
      return "rewatched";
    case "review_published":
      return entry.review?.verdict ? "reviewed & gave a verdict on" : "published a review for";
    case "review_commented":
      return "commented on a review of";
    case "review_liked":
      return "liked a review of";
    case "user_followed":
      return "started following";
    default:
      return "interacted with";
  }
}

export default function FeedPage() {
  const [items, setItems] = useState([]);
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [commentsReview, setCommentsReview] = useState(null);

  const loadFeed = useCallback(async (pageNum = 1, signal) => {
    setLoading(true);
    setError("");
    try {
      const res = await fetchSocialFeed({ page: pageNum, limit: 20 }, { signal });
      if (signal?.aborted) return;
      setItems((prev) => {
        const incoming = res.items || [];
        if (pageNum === 1) return incoming;
        const seen = new Set(prev.map((entry) => entry.id));
        return [...prev, ...incoming.filter((entry) => !seen.has(entry.id))];
      });
      setHasNext(Boolean(res.has_next));
      setPage(pageNum);
    } catch (err) {
      if (err?.name !== "AbortError" && !signal?.aborted) {
        setError(err?.message || "Unable to load your activity feed.");
      }
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    loadFeed(1, controller.signal);
    return () => controller.abort();
  }, [loadFeed]);

  return (
    <div className="stack-lg">
      <div className="page-header">
        <div>
          <h1>Activity Feed</h1>
          <p className="muted">
            Latest watches, reviews, verdicts, and discussions from people you follow.
          </p>
        </div>
        <div className="row-actions">
          <button
            type="button"
            className="button button-secondary"
            disabled={loading}
            onClick={() => loadFeed(1)}
          >
            Refresh
          </button>
          <Link to="/friends" className="button">
            Find Friends
          </Link>
        </div>
      </div>

      {error && (
        <div className="alert alert-error section-error" role="alert">
          <span>{error}</span>
          <button type="button" className="button button-secondary" onClick={() => loadFeed(1)}>
            Retry
          </button>
        </div>
      )}

      {loading && items.length === 0 ? (
        <div className="stack-sm">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="card skeleton-card" style={{ minHeight: "100px" }} />
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="card empty-state stack-sm">
          <p className="muted">
            Your feed is quiet right now. Follow other CineMate members to see what they are watching and reviewing!
          </p>
          <div>
            <Link to="/friends" className="button">
              Discover People
            </Link>
          </div>
        </div>
      ) : (
        <div className="stack-sm">
          {items.map((entry) => {
            const actor = entry.actor || {};
            const actorName = actor.display_name || (actor.username ? `@${actor.username}` : "CineMate User");
            const media = entry.media;
            const mediaPath =
              media && (media.media_type === "tv" ? `/tv/${media.tmdb_id}` : `/movies/${media.tmdb_id}`);
            const posterUrl = media?.poster_path ? getTmdbImageUrl(media.poster_path, "w185") : null;

            return (
              <article key={entry.id} className="card feed-card stack-sm" data-testid={`feed-item-${entry.id}`}>
                <div className="feed-header">
                  <div className="friend-identity">
                    <Link to={actor.id ? `/users/${actor.id}` : "#"} className="friend-identity">
                      {actor.profile_picture_url ? (
                        <img src={actor.profile_picture_url} alt={actorName} className="friend-avatar" />
                      ) : (
                        <div className="friend-avatar friend-avatar-fallback">
                          {actorName[0].toUpperCase()}
                        </div>
                      )}
                      <span>
                        <strong>{actorName}</strong>{" "}
                        {actor.username && actor.display_name && (
                          <span className="muted">@{actor.username}</span>
                        )}
                      </span>
                    </Link>
                    <span className="muted">{activityLabel(entry)}</span>
                    {entry.target_user && (
                      <Link to={`/users/${entry.target_user.id}`} className="nav-link">
                        <strong>
                          {entry.target_user.username
                            ? `@${entry.target_user.username}`
                            : entry.target_user.display_name}
                        </strong>
                      </Link>
                    )}
                  </div>
                  <span className="muted" style={{ fontSize: "0.82rem" }}>
                    {formatRelativeTime(entry.created_at)}
                  </span>
                </div>

                {media && (
                  <div className="feed-media-row">
                    <Link to={mediaPath} className="collection-item-link">
                      {posterUrl ? (
                        <img src={posterUrl} alt={media.title} className="collection-item-thumb" loading="lazy" />
                      ) : (
                        <div className="collection-item-thumb movie-poster-fallback">N/A</div>
                      )}
                      <div>
                        <strong>{media.title}</strong>
                        <div className="muted" style={{ fontSize: "0.82rem" }}>
                          {media.media_type === "tv" ? "TV Show" : "Movie"}
                          {media.release_year ? ` · ${media.release_year}` : ""}
                        </div>
                      </div>
                    </Link>
                  </div>
                )}

                {entry.review && (
                  <div className="feed-review-box stack-xs">
                    <div className="row-actions" style={{ alignItems: "center" }}>
                      {entry.review.verdict && <VerdictBadge verdict={entry.review.verdict} />}
                      {entry.review.title && <strong>{entry.review.title}</strong>}
                    </div>
                    {entry.review.body_preview && (
                      <p className="muted" style={{ margin: 0 }}>
                        {entry.review.contains_spoilers ? "Contains spoilers — open discussion to read." : entry.review.body_preview}
                      </p>
                    )}
                    {entry.comment_preview && (
                      <p className="muted" style={{ margin: 0 }}>
                        &ldquo;{entry.comment_preview}&rdquo;
                      </p>
                    )}
                    <div>
                      <button
                        type="button"
                        className="button button-secondary"
                        onClick={() =>
                          setCommentsReview({
                            id: entry.review.id,
                            title: entry.review.title || media?.title || "Review",
                            movie_snapshot: media || {},
                          })
                        }
                      >
                        Comments &amp; Discussion
                      </button>
                    </div>
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}

      {hasNext && (
        <div className="row-actions">
          <button
            type="button"
            className="button button-secondary"
            disabled={loading}
            onClick={() => loadFeed(page + 1)}
          >
            {loading ? "Loading..." : "Load More"}
          </button>
        </div>
      )}

      <ReviewCommentsModal
        open={Boolean(commentsReview)}
        review={commentsReview}
        onClose={() => setCommentsReview(null)}
      />
    </div>
  );
}
