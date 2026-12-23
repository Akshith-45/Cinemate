import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  acceptFollowRequest,
  cancelFollowRequest,
  declineFollowRequest,
  fetchFriendSuggestions,
  fetchIncomingFollowRequests,
  followUser,
  searchUsers,
  unfollowUser,
} from "../api/socialApi";

function UserDiscoveryCard({ person, onToggleFollow, busyUserId }) {
  const comp = person.compatibility;
  const label = person.username ? `@${person.username}` : person.display_name || "RAID User";
  const isPrivateLocked = person.profile_visibility === "private" && !person.is_following;
  const buttonLabel =
    busyUserId === person.id
      ? "Updating..."
      : person.is_following
        ? "Following"
        : person.request_pending
          ? "Requested"
          : "Follow";

  return (
    <article className="card stack-sm friend-card" data-testid={`user-card-${person.id}`}>
      <div className="friend-card-top">
        <Link to={`/users/${person.id}`} className="friend-identity">
          {person.profile_picture_url ? (
            <img
              src={person.profile_picture_url}
              alt={person.display_name || label}
              className="friend-avatar"
            />
          ) : (
            <div className="friend-avatar friend-avatar-fallback">
              {(person.display_name || person.username || "C")[0].toUpperCase()}
            </div>
          )}
          <div>
            <strong>{person.display_name || label}</strong>
            {person.username && (
              <div className="muted" style={{ fontSize: "0.85rem" }}>
                @{person.username}
              </div>
            )}
          </div>
        </Link>

        <div className="row-actions" style={{ gap: "0.45rem" }}>
          <button
            type="button"
            className={`button ${person.is_following || person.request_pending ? "button-secondary" : ""}`}
            disabled={busyUserId === person.id}
            onClick={() => onToggleFollow(person)}
          >
            {buttonLabel}
          </button>
          <Link
            to={`/messages?to=${encodeURIComponent(person.id)}`}
            className="button button-secondary"
            aria-label={`Message ${label}`}
          >
            Message
          </Link>
        </div>
      </div>

      {person.bio && <p className="muted friend-bio">{person.bio}</p>}

      {comp && (
        <div className="compatibility-pill-box">
          <div className="compatibility-score-line">
            <strong>
              {comp.insufficient_overlap
                ? "New taste profile"
                : `${Math.round(comp.compatibility_score)}% Taste Match`}
            </strong>
            {comp.common_watched_count > 0 && (
              <span className="muted" style={{ fontSize: "0.82rem" }}>
                {comp.common_watched_count} shared watched
              </span>
            )}
          </div>
          {comp.shared_genres?.length > 0 && (
            <div className="chip-row">
              {comp.shared_genres.map((genre) => (
                <span key={genre} className="badge">
                  {genre}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="muted" style={{ fontSize: "0.82rem" }}>
        {isPrivateLocked ? (
          "Private account · Follow to view stats"
        ) : (
          <>
            {person.stats?.followers_count ?? 0} followers &middot;{" "}
            {person.stats?.reviews_count ?? 0} reviews
          </>
        )}
      </div>
    </article>
  );
}

export default function FriendsPage() {
  const [searchInput, setSearchInput] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [suggestions, setSuggestions] = useState([]);
  const [suggestionsLoading, setSuggestionsLoading] = useState(true);
  const [suggestionsError, setSuggestionsError] = useState("");

  const [users, setUsers] = useState([]);
  const [usersPage, setUsersPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [usersLoading, setUsersLoading] = useState(true);
  const [usersError, setUsersError] = useState("");
  const [busyUserId, setBusyUserId] = useState("");
  const [actionError, setActionError] = useState("");
  const [incomingRequests, setIncomingRequests] = useState([]);
  const [requestBusyId, setRequestBusyId] = useState("");

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedQuery(searchInput.trim()), 300);
    return () => clearTimeout(timer);
  }, [searchInput]);

  const loadSuggestions = useCallback(async (signal) => {
    setSuggestionsLoading(true);
    setSuggestionsError("");
    try {
      const res = await fetchFriendSuggestions({ limit: 8 }, { signal });
      if (!signal?.aborted) setSuggestions(res.items || []);
    } catch (err) {
      if (err?.name !== "AbortError" && !signal?.aborted) {
        setSuggestionsError(err?.message || "Unable to load taste-matched suggestions.");
      }
    } finally {
      if (!signal?.aborted) setSuggestionsLoading(false);
    }
  }, []);

  const loadUsers = useCallback(
    async (pageNum = 1, signal) => {
      setUsersLoading(true);
      setUsersError("");
      try {
        const res = await searchUsers(
          { query: debouncedQuery, page: pageNum, limit: 12 },
          { signal }
        );
        if (signal?.aborted) return;
        setUsers((prev) => (pageNum === 1 ? res.items || [] : [...prev, ...(res.items || [])]));
        setHasNext(Boolean(res.has_next));
        setUsersPage(pageNum);
      } catch (err) {
        if (err?.name !== "AbortError" && !signal?.aborted) {
          setUsersError(err?.message || "Unable to search RAID users.");
        }
      } finally {
        if (!signal?.aborted) setUsersLoading(false);
      }
    },
    [debouncedQuery]
  );

  const loadIncomingRequests = useCallback(async () => {
    if (typeof fetchIncomingFollowRequests !== "function") return;
    try {
      const res = await fetchIncomingFollowRequests({ page: 1, limit: 20 });
      setIncomingRequests(res?.items || []);
    } catch {
      // Non-blocking: follow requests panel stays hidden if unavailable
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    loadSuggestions(controller.signal);
    loadIncomingRequests();
    return () => controller.abort();
  }, [loadSuggestions, loadIncomingRequests]);

  useEffect(() => {
    const controller = new AbortController();
    loadUsers(1, controller.signal);
    return () => controller.abort();
  }, [loadUsers]);

  async function handleToggleFollow(person) {
    setBusyUserId(person.id);
    setActionError("");
    try {
      const res = person.is_following
        ? await unfollowUser(person.id)
        : person.request_pending
          ? await cancelFollowRequest(person.id)
          : await followUser(person.id);
      const patchList = (list) =>
        list.map((u) =>
          u.id === person.id
            ? {
                ...u,
                is_following: Boolean(res.is_following),
                request_pending: Boolean(res.request_pending),
                follow_status:
                  res.follow_status ||
                  (res.is_following ? "following" : res.request_pending ? "requested" : "none"),
                stats:
                  typeof res.followers_count === "number"
                    ? { ...(u.stats || {}), followers_count: res.followers_count }
                    : u.stats,
              }
            : u
        );
      setSuggestions(patchList);
      setUsers(patchList);
    } catch (err) {
      setActionError(err?.message || "Unable to update follow status.");
    } finally {
      setBusyUserId("");
    }
  }

  async function handleRespondFollowRequest(requester, decision) {
    setRequestBusyId(requester.id);
    setActionError("");
    try {
      if (decision === "accept") {
        await acceptFollowRequest(requester.id);
      } else {
        await declineFollowRequest(requester.id);
      }
      setIncomingRequests((prev) => prev.filter((item) => item.id !== requester.id));
    } catch (err) {
      setActionError(err?.message || "Unable to update follow request.");
    } finally {
      setRequestBusyId("");
    }
  }

  return (
    <div className="stack-lg">
      <div className="page-header">
        <div>
          <h1>Find Friends</h1>
          <p className="muted">
            Discover RAID members, compare movie taste compatibility, and follow people you click with.
          </p>
        </div>
      </div>

      {actionError && (
        <div className="alert alert-error" role="alert">
          {actionError}
        </div>
      )}

      {incomingRequests.length > 0 && (
        <section className="stack-sm" aria-label="Incoming follow requests">
          <div className="section-header">
            <div>
              <h2>Follow Requests ({incomingRequests.length})</h2>
              <p className="muted">Approve or decline people requesting to follow your private profile.</p>
            </div>
          </div>
          <div className="friends-grid">
            {incomingRequests.map((requester) => (
              <article key={requester.id} className="card stack-sm friend-card">
                <div className="friend-card-top">
                  <Link to={`/users/${requester.id}`} className="friend-identity">
                    <div className="friend-avatar friend-avatar-fallback">
                      {(requester.display_name || requester.username || "C")[0].toUpperCase()}
                    </div>
                    <div>
                      <strong>{requester.display_name || requester.username}</strong>
                      {requester.username && (
                        <div className="muted" style={{ fontSize: "0.85rem" }}>
                          @{requester.username}
                        </div>
                      )}
                    </div>
                  </Link>
                  <div className="row-actions" style={{ gap: "0.5rem" }}>
                    <button
                      type="button"
                      className="button"
                      disabled={requestBusyId === requester.id}
                      onClick={() => handleRespondFollowRequest(requester, "accept")}
                    >
                      Accept
                    </button>
                    <button
                      type="button"
                      className="button button-secondary"
                      disabled={requestBusyId === requester.id}
                      onClick={() => handleRespondFollowRequest(requester, "decline")}
                    >
                      Decline
                    </button>
                  </div>
                </div>
              </article>
            ))}
          </div>
        </section>
      )}

      {!searchInput.trim() && !debouncedQuery && (
        <section className="stack-sm">
          <div className="section-header">
            <div>
              <h2>Suggested Taste Matches</h2>
              <p className="muted">Powered by your RAID preference and watching compatibility.</p>
            </div>
          </div>

          {suggestionsError && (
            <div className="alert alert-error section-error" role="alert">
              <span>{suggestionsError}</span>
              <button type="button" className="button button-secondary" onClick={() => loadSuggestions()}>
                Retry
              </button>
            </div>
          )}

          {suggestionsLoading ? (
            <div className="card">
              <p className="muted">Finding compatible movie lovers...</p>
            </div>
          ) : suggestions.length === 0 ? (
            <div className="card empty-state">
              <p className="muted">No new friend suggestions right now.</p>
            </div>
          ) : (
            <div className="friends-grid">
              {suggestions.map((person) => (
                <UserDiscoveryCard
                  key={person.id}
                  person={person}
                  onToggleFollow={handleToggleFollow}
                  busyUserId={busyUserId}
                />
              ))}
            </div>
          )}
        </section>
      )}

      <section className="stack-sm">
        <div className="section-header">
          <div>
            <h2>{debouncedQuery ? `Search Results for "${debouncedQuery}"` : "Discover People"}</h2>
          </div>
          <input
            type="search"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Search by username or display name..."
            aria-label="Search users by username or display name"
            style={{ maxWidth: "320px", width: "100%" }}
          />
        </div>

        {usersError && (
          <div className="alert alert-error section-error" role="alert">
            <span>{usersError}</span>
            <button type="button" className="button button-secondary" onClick={() => loadUsers(1)}>
              Retry
            </button>
          </div>
        )}

        {usersLoading && users.length === 0 ? (
          <div className="card">
            <p className="muted">Searching RAID users...</p>
          </div>
        ) : users.length === 0 ? (
          <div className="card empty-state">
            <p className="muted">
              {debouncedQuery
                ? `No users found matching "${debouncedQuery}".`
                : "No discoverable users yet."}
            </p>
          </div>
        ) : (
          <div className="friends-grid">
            {users.map((person) => (
              <UserDiscoveryCard
                key={person.id}
                person={person}
                onToggleFollow={handleToggleFollow}
                busyUserId={busyUserId}
              />
            ))}
          </div>
        )}

        {hasNext && (
          <div className="row-actions">
            <button
              type="button"
              className="button button-secondary"
              disabled={usersLoading}
              onClick={() => loadUsers(usersPage + 1)}
            >
              {usersLoading ? "Loading..." : "Load More People"}
            </button>
          </div>
        )}
      </section>
    </div>
  );
}
