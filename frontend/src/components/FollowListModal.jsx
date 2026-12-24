import { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";
import {
  fetchUserFollowers,
  fetchUserFollowing,
  followUser,
  unfollowUser,
} from "../api/socialApi";
import { useAuth } from "../context/AuthContext";
import UserAvatar from "./UserAvatar";

export default function FollowListModal({ isOpen, mode = "followers", userId, onClose, onFollowChange }) {
  const { user: currentUser } = useAuth();
  const [items, setItems] = useState([]);
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState("");

  const loadList = useCallback(
    async (pageNum = 1, signal) => {
      if (!userId) return;
      setLoading(true);
      setError("");
      try {
        const fn = mode === "following" ? fetchUserFollowing : fetchUserFollowers;
        const res = await fn(userId, { page: pageNum, limit: 20 }, { signal });
        if (signal?.aborted) return;
        setItems((prev) => (pageNum === 1 ? res.items || [] : [...prev, ...(res.items || [])]));
        setHasNext(Boolean(res.has_next));
        setPage(pageNum);
      } catch (err) {
        if (err?.name !== "AbortError" && !signal?.aborted) {
          setError(err?.message || `Unable to load ${mode}.`);
        }
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [userId, mode]
  );

  useEffect(() => {
    if (!isOpen) return;
    const controller = new AbortController();
    loadList(1, controller.signal);
    return () => controller.abort();
  }, [isOpen, loadList]);

  if (!isOpen) return null;

  async function handleToggle(person) {
    setBusyId(person.id);
    setError("");
    try {
      const res = person.is_following
        ? await unfollowUser(person.id)
        : await followUser(person.id);
      setItems((prev) =>
        prev.map((u) => (u.id === person.id ? { ...u, is_following: res.is_following } : u))
      );
      if (onFollowChange) onFollowChange();
    } catch (err) {
      setError(err?.message || "Unable to update follow status.");
    } finally {
      setBusyId("");
    }
  }

  const modalContent = (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="follow-modal-title">
      <div className="modal-panel card stack">
        <div className="section-header">
          <h2 id="follow-modal-title">{mode === "following" ? "Following" : "Followers"}</h2>
          <button type="button" className="button button-secondary" onClick={onClose}>
            Close
          </button>
        </div>

        {error && (
          <div className="alert alert-error" role="alert">
            {error}
          </div>
        )}

        {loading && items.length === 0 ? (
          <p className="muted">Loading...</p>
        ) : items.length === 0 ? (
          <p className="muted">
            {mode === "following" ? "Not following anyone yet." : "No followers yet."}
          </p>
        ) : (
          <div className="stack-xs">
            {items.map((person) => (
              <div key={person.id} className="activity-list-row card">
                <Link to={`/users/${person.id}`} className="friend-identity" onClick={onClose}>
                  <UserAvatar user={person} />
                  <div className="friend-identity-text">
                    <strong className="friend-display-name">
                      {person.display_name || person.username}
                    </strong>
                    {person.username && (
                      <div className="muted friend-username">
                        @{person.username}
                      </div>
                    )}
                  </div>
                </Link>

                {currentUser?.id !== person.id && (
                  <button
                    type="button"
                    className={`button ${person.is_following ? "button-secondary" : ""}`}
                    disabled={busyId === person.id}
                    onClick={() => handleToggle(person)}
                  >
                    {person.is_following ? "Following" : "Follow"}
                  </button>
                )}
              </div>
            ))}
          </div>
        )}

        {hasNext && (
          <div className="row-actions">
            <button
              type="button"
              className="button button-secondary"
              disabled={loading}
              onClick={() => loadList(page + 1)}
            >
              {loading ? "Loading..." : "Load More"}
            </button>
          </div>
        )}
      </div>
    </div>
  );

  return typeof document !== "undefined" ? createPortal(modalContent, document.body) : modalContent;
}
