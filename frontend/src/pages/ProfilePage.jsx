import { useCallback, useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import {
  deleteReview,
  fetchUserReviews,
  likeReview,
  unlikeReview,
  updateReview,
} from "../api/reviewApi";
import { fetchOwnProfile, fetchUserProfileById } from "../api/userApi";
import { fetchUserProfileGist } from "../api/gistApi";
import { fetchUserCompatibility, followUser, unfollowUser } from "../api/socialApi";
import { fetchUserAchievements } from "../api/achievementApi";
import FollowListModal from "../components/FollowListModal";
import PreferenceEditor from "../components/PreferenceEditor";
import ProfileActivitySection from "../components/ProfileActivitySection";
import ProfileCollectionsSection from "../components/ProfileCollectionsSection";
import ProfileEditModal from "../components/ProfileEditModal";
import ReviewCard from "../components/ReviewCard";
import ReviewCommentsModal from "../components/ReviewCommentsModal";
import ReviewFormModal from "../components/ReviewFormModal";
import { useAuth } from "../context/AuthContext";

function formatJoinedDate(isoDate) {
  if (!isoDate) return "";
  try {
    return new Date(isoDate).toLocaleDateString(undefined, {
      year: "numeric",
      month: "short",
    });
  } catch {
    return "";
  }
}

export default function ProfilePage() {
  const { userId: routeUserId } = useParams();
  const [searchParams] = useSearchParams();
  const { user: currentUser, isAuthenticated, setAuthenticatedUser } = useAuth();

  const isOwnProfile = !routeUserId || (currentUser?.id && routeUserId === currentUser.id);
  const targetUserId = routeUserId || currentUser?.id || "";

  const [profileUser, setProfileUser] = useState(isOwnProfile ? currentUser : null);
  const [profileLoading, setProfileLoading] = useState(true);
  const [profileError, setProfileError] = useState("");

  const requestedTab = searchParams.get("tab");
  const [activeTab, setActiveTab] = useState(
    requestedTab === "preferences" && isOwnProfile
      ? "preferences"
      : requestedTab === "gist"
        ? "gist"
        : "reviews"
  );
  const [activityCounts, setActivityCounts] = useState(null);
  const [mediaFilter, setMediaFilter] = useState("all"); // "all" | "movie" | "tv"
  const [viewMode, setViewMode] = useState("list"); // "list" | "grid"
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");

  const [reviews, setReviews] = useState([]);
  const [totalReviews, setTotalReviews] = useState(0);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(false);
  const [reviewsLoading, setReviewsLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [reviewsError, setReviewsError] = useState("");
  const [reviewsPrivate, setReviewsPrivate] = useState(false);

  const [editProfileOpen, setEditProfileOpen] = useState(false);
  const [editingReview, setEditingReview] = useState(null);
  const [savingReview, setSavingReview] = useState(false);
  const [reviewFormError, setReviewFormError] = useState("");
  const [commentsReview, setCommentsReview] = useState(null);
  const [likingId, setLikingId] = useState(null);
  const [followBusy, setFollowBusy] = useState(false);
  const [followModalMode, setFollowModalMode] = useState(null);
  const [compatibility, setCompatibility] = useState(null);
  const [achievementSummary, setAchievementSummary] = useState(null);
  const [profileGist, setProfileGist] = useState(null);
  const [profileGistLoading, setProfileGistLoading] = useState(false);
  const [profileGistPrivate, setProfileGistPrivate] = useState(false);
  const [profileGistError, setProfileGistError] = useState("");

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
    }, 300);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    if (isOwnProfile && currentUser) {
      setProfileUser((prev) => ({ ...(prev || {}), ...currentUser }));
    }
  }, [isOwnProfile, currentUser]);

  const loadProfile = useCallback(async () => {
    if (!targetUserId) {
      setProfileLoading(false);
      return;
    }
    setProfileLoading(true);
    setProfileError("");
    try {
      const res = isOwnProfile
        ? await fetchOwnProfile()
        : await fetchUserProfileById(targetUserId);
      const fetched = res?.data?.user || null;
      setProfileUser(fetched);
      if (isOwnProfile && fetched) {
        setAuthenticatedUser(fetched);
      }
    } catch (err) {
      setProfileError(err.message || "Unable to load profile.");
    } finally {
      setProfileLoading(false);
    }
  }, [isOwnProfile, targetUserId, setAuthenticatedUser]);

  useEffect(() => {
    loadProfile();
  }, [loadProfile]);

  useEffect(() => {
    if (!isAuthenticated || !targetUserId || profileUser?.profile_visibility === "private") {
      setAchievementSummary(null);
      return;
    }
    const controller = new AbortController();
    fetchUserAchievements(targetUserId, { signal: controller.signal })
      .then((res) => {
        if (!controller.signal.aborted) setAchievementSummary(res?.summary || null);
      })
      .catch(() => {
        if (!controller.signal.aborted) setAchievementSummary(null);
      });
    return () => controller.abort();
  }, [isAuthenticated, targetUserId, profileUser?.profile_visibility]);

  useEffect(() => {
    if (isOwnProfile || !isAuthenticated || !targetUserId || profileUser?.profile_visibility === "private") {
      setCompatibility(null);
      return;
    }
    const controller = new AbortController();
    fetchUserCompatibility(targetUserId, { signal: controller.signal })
      .then((res) => {
        if (!controller.signal.aborted) setCompatibility(res?.compatibility || null);
      })
      .catch(() => {
        if (!controller.signal.aborted) setCompatibility(null);
      });
    return () => controller.abort();
  }, [isOwnProfile, isAuthenticated, targetUserId, profileUser?.profile_visibility]);

  useEffect(() => {
    setProfileGist(null);
    setProfileGistPrivate(false);
    setProfileGistError("");
    if (!isAuthenticated || !targetUserId || (profileUser?.profile_visibility === "private" && !isOwnProfile)) {
      setProfileGistLoading(false);
      if (profileUser?.profile_visibility === "private" && !isOwnProfile) {
        setProfileGistPrivate(true);
      }
      return;
    }
    const controller = new AbortController();
    setProfileGistLoading(true);
    fetchUserProfileGist(targetUserId, { signal: controller.signal })
      .then((res) => {
        if (!controller.signal.aborted) {
          setProfileGist(res?.gist || null);
        }
      })
      .catch((err) => {
        if (err?.name === "AbortError" || controller.signal.aborted) return;
        if (err?.status === 403) {
          setProfileGistPrivate(true);
        } else {
          setProfileGistError(err?.message || "Unable to load Cinematic Gist.");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setProfileGistLoading(false);
      });
    return () => controller.abort();
  }, [isAuthenticated, isOwnProfile, targetUserId, profileUser?.profile_visibility, profileUser?.privacy_settings?.show_gist]);

  async function handleToggleFollow() {
    if (!profileUser || isOwnProfile) return;
    setFollowBusy(true);
    try {
      const res = profileUser.is_following
        ? await unfollowUser(profileUser.id)
        : await followUser(profileUser.id);
      setProfileUser((prev) =>
        prev
          ? {
              ...prev,
              is_following: res.is_following,
              stats: { ...(prev.stats || {}), followers_count: res.followers_count },
            }
          : prev
      );
    } catch (err) {
      setProfileError(err?.message || "Unable to update follow status.");
    } finally {
      setFollowBusy(false);
    }
  }

  const loadReviews = useCallback(
    async ({ pageToLoad = 1, append = false } = {}) => {
      if (!targetUserId) {
        setReviewsLoading(false);
        return;
      }
      if (append) {
        setLoadingMore(true);
      } else {
        setReviewsLoading(true);
      }
      setReviewsError("");
      setReviewsPrivate(false);

      try {
        const res = await fetchUserReviews(targetUserId, {
          media_type: mediaFilter === "all" ? undefined : mediaFilter,
          search: debouncedSearch || undefined,
          page: pageToLoad,
          limit: 12,
        });
        const data = res?.data || {};
        const items = data.items || [];
        setReviews((prev) => (append ? [...prev, ...items] : items));
        setTotalReviews(data.total_count ?? items.length);
        setPage(pageToLoad);
        setHasMore(Boolean(data.has_more));
      } catch (err) {
        if (err.status === 403 || err.code === "REVIEW_PRIVATE") {
          setReviewsPrivate(true);
          setReviews([]);
          setTotalReviews(0);
        } else {
          setReviewsError(err.message || "Unable to load reviews.");
        }
      } finally {
        setReviewsLoading(false);
        setLoadingMore(false);
      }
    },
    [targetUserId, mediaFilter, debouncedSearch]
  );

  useEffect(() => {
    if (profileUser?.profile_visibility === "private" && !isOwnProfile) {
      setReviewsPrivate(true);
      setReviewsLoading(false);
      return;
    }
    loadReviews({ pageToLoad: 1, append: false });
  }, [loadReviews, profileUser?.profile_visibility, isOwnProfile]);

  async function handleSaveReviewEdit(payload) {
    if (!editingReview) return;
    setSavingReview(true);
    setReviewFormError("");
    try {
      const res = await updateReview(editingReview.id, payload);
      const updated = res?.data?.review;
      if (updated) {
        setReviews((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
      }
      setEditingReview(null);
    } catch (err) {
      setReviewFormError(err.message || "Unable to update review.");
    } finally {
      setSavingReview(false);
    }
  }

  async function handleDeleteReview(review) {
    if (!window.confirm("Delete this review? You can write a new review anytime.")) {
      return;
    }
    try {
      await deleteReview(review.id);
      setReviews((prev) => prev.filter((r) => r.id !== review.id));
      setTotalReviews((prev) => Math.max(0, prev - 1));
      setProfileUser((prev) =>
        prev?.stats
          ? {
              ...prev,
              stats: {
                ...prev.stats,
                reviews_count: Math.max(0, (prev.stats.reviews_count || 0) - 1),
              },
            }
          : prev
      );
    } catch (err) {
      setReviewsError(err.message || "Unable to delete review.");
    }
  }

  async function handleToggleLike(review) {
    if (!isAuthenticated) return;
    setLikingId(review.id);
    try {
      const res = review.liked_by_me
        ? await unlikeReview(review.id)
        : await likeReview(review.id);
      const nextLikes = res?.data?.likes_count;
      setReviews((prev) =>
        prev.map((item) =>
          item.id === review.id
            ? {
                ...item,
                liked_by_me: !review.liked_by_me,
                likes_count: typeof nextLikes === "number" ? nextLikes : item.likes_count,
              }
            : item
        )
      );
    } catch (err) {
      setReviewsError(err.message || "Unable to update review like.");
    } finally {
      setLikingId(null);
    }
  }

  if (profileLoading && !profileUser) {
    return (
      <div className="card stack">
        <div className="skeleton-line skeleton-line-lg" />
        <div className="skeleton-line" />
        <div className="skeleton-line skeleton-line-sm" />
      </div>
    );
  }

  if (profileError && !profileUser) {
    return (
      <div className="card stack">
        <div className="alert alert-error" role="alert">
          {profileError}
        </div>
        <div>
          <Link to="/" className="button button-secondary">
            Back to Discover
          </Link>
        </div>
      </div>
    );
  }

  const displayName = profileUser?.display_name || "CineMate Member";
  const username = profileUser?.username;
  const joinedLabel = formatJoinedDate(profileUser?.created_at);
  const stats = profileUser?.stats || {};
  const reviewsCountDisplay =
    typeof stats.reviews_count === "number" ? stats.reviews_count : totalReviews;
  const isPrivateProfile = profileUser?.profile_visibility === "private" && !isOwnProfile;
  const gistBody =
    profileGist?.gist && typeof profileGist.gist === "object" ? profileGist.gist : profileGist;
  const gistReady =
    Boolean(gistBody?.title) &&
    !profileGist?.insufficient_activity &&
    gistBody?.status !== "insufficient_activity" &&
    !profileGistPrivate;

  return (
    <div className="stack-lg profile-page">
      <section className="profile-hero card">
        <div className="profile-hero-main">
          {profileUser?.profile_picture_url ? (
            <img
              src={profileUser.profile_picture_url}
              alt={displayName}
              className="profile-avatar-lg"
            />
          ) : (
            <div className="profile-avatar-fallback" aria-hidden="true">
              {displayName[0].toUpperCase()}
            </div>
          )}

          <div className="profile-identity stack-sm">
            <div className="profile-name-row">
              <div>
                <h1 className="profile-display-name">{displayName}</h1>
                {username && <p className="profile-username muted">@{username}</p>}
              </div>
              {isOwnProfile ? (
                <button
                  type="button"
                  className="button button-secondary"
                  onClick={() => setEditProfileOpen(true)}
                >
                  Edit Profile
                </button>
              ) : (
                isAuthenticated &&
                !isPrivateProfile && (
                  <button
                    type="button"
                    className={`button ${profileUser?.is_following ? "button-secondary" : ""}`}
                    disabled={followBusy}
                    onClick={handleToggleFollow}
                  >
                    {followBusy
                      ? "Updating..."
                      : profileUser?.is_following
                        ? "Following"
                        : "Follow"}
                  </button>
                )
              )}
            </div>

            {profileUser?.bio && <p className="profile-bio">{profileUser.bio}</p>}

            <div className="profile-stats-row">
              <div className="profile-stat">
                <strong>{isPrivateProfile ? "—" : reviewsCountDisplay}</strong>
                <span className="muted">Reviews</span>
              </div>
              <button
                type="button"
                className="profile-stat profile-stat-btn"
                disabled={isPrivateProfile}
                onClick={() => !isPrivateProfile && setFollowModalMode("followers")}
              >
                <strong>{isPrivateProfile ? "—" : (stats.followers_count ?? 0)}</strong>
                <span className="muted">Followers</span>
              </button>
              <button
                type="button"
                className="profile-stat profile-stat-btn"
                disabled={isPrivateProfile}
                onClick={() => !isPrivateProfile && setFollowModalMode("following")}
              >
                <strong>{isPrivateProfile ? "—" : (stats.following_count ?? 0)}</strong>
                <span className="muted">Following</span>
              </button>
              {joinedLabel && (
                <div className="profile-joined muted">Joined {joinedLabel}</div>
              )}
            </div>

            {!isPrivateProfile && achievementSummary && (
              <div className="row-actions" style={{ alignItems: "center" }}>
                <span className="badge">
                  🏆 {achievementSummary.unlocked_count ?? 0} Badges &middot;{" "}
                  {achievementSummary.total_points ?? 0} pts
                </span>
                {(achievementSummary.recently_unlocked || []).slice(0, 4).map((b) => (
                  <span key={b.achievement_id} title={b.name} aria-label={b.name}>
                    {b.icon}
                  </span>
                ))}
                {isOwnProfile && (
                  <Link to="/achievements" className="nav-link" style={{ fontSize: "0.85rem" }}>
                    View Badges &amp; Challenges &rarr;
                  </Link>
                )}
              </div>
            )}

            {!isOwnProfile && !isPrivateProfile && compatibility && (
              <div className="compatibility-pill-box">
                <div className="compatibility-score-line">
                  <strong>
                    {compatibility.insufficient_overlap
                      ? "Taste Compatibility: Building overlap"
                      : `${Math.round(compatibility.compatibility_score)}% Taste Compatibility`}
                  </strong>
                  {compatibility.common_watched_count > 0 && (
                    <span className="muted" style={{ fontSize: "0.85rem" }}>
                      {compatibility.common_watched_count} shared watched titles
                    </span>
                  )}
                </div>
                {compatibility.shared_genres?.length > 0 && (
                  <div className="chip-row">
                    {compatibility.shared_genres.slice(0, 6).map((genre) => (
                      <span key={genre} className="badge">
                        {genre}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            )}

            {!isPrivateProfile && gistReady && (
              <div className="compatibility-pill-box" data-testid="profile-gist-preview">
                <div className="section-header">
                  <strong>{gistBody.title}</strong>
                  <button
                    type="button"
                    className="button button-secondary"
                    onClick={() => setActiveTab("gist")}
                  >
                    View Cinematic Gist
                  </button>
                </div>
                {(gistBody.allegation || gistBody.punchline) && (
                  <p className="muted" style={{ margin: 0, fontSize: "0.88rem" }}>
                    &ldquo;{gistBody.allegation || gistBody.punchline}&rdquo;
                  </p>
                )}
              </div>
            )}
          </div>
        </div>
      </section>

      <nav className="profile-tabs" aria-label="Profile sections">
        <button
          type="button"
          className={`profile-tab ${activeTab === "reviews" ? "is-active" : ""}`}
          onClick={() => setActiveTab("reviews")}
        >
          Reviews
        </button>
        <button
          type="button"
          className={`profile-tab ${activeTab === "watched" ? "is-active" : ""}`}
          onClick={() => setActiveTab("watched")}
        >
          Watched{activityCounts ? ` (${activityCounts.watched})` : ""}
        </button>
        <button
          type="button"
          className={`profile-tab ${activeTab === "watchlist" ? "is-active" : ""}`}
          onClick={() => setActiveTab("watchlist")}
        >
          Watchlist{activityCounts ? ` (${activityCounts.watchlist})` : ""}
        </button>
        <button
          type="button"
          className={`profile-tab ${activeTab === "rewatched" ? "is-active" : ""}`}
          onClick={() => setActiveTab("rewatched")}
        >
          Rewatched{activityCounts ? ` (${activityCounts.rewatched})` : ""}
        </button>
        <button
          type="button"
          className={`profile-tab ${activeTab === "ratings" ? "is-active" : ""}`}
          onClick={() => setActiveTab("ratings")}
        >
          Ratings{activityCounts ? ` (${activityCounts.ratings})` : ""}
        </button>
        <button
          type="button"
          className={`profile-tab ${activeTab === "collections" ? "is-active" : ""}`}
          onClick={() => setActiveTab("collections")}
        >
          Collections
        </button>
        <button
          type="button"
          className={`profile-tab ${activeTab === "gist" ? "is-active" : ""}`}
          onClick={() => setActiveTab("gist")}
        >
          Gist
        </button>
        {isOwnProfile && (
          <button
            type="button"
            className={`profile-tab ${activeTab === "preferences" ? "is-active" : ""}`}
            onClick={() => setActiveTab("preferences")}
          >
            Preferences
          </button>
        )}
      </nav>

      {activeTab === "preferences" && isOwnProfile ? (
        <PreferenceEditor mode="profile" />
      ) : ["watched", "watchlist", "rewatched", "ratings"].includes(activeTab) ? (
        <ProfileActivitySection
          userId={targetUserId}
          category={activeTab}
          onCountsLoaded={setActivityCounts}
        />
      ) : activeTab === "collections" ? (
        <ProfileCollectionsSection userId={targetUserId} isOwnProfile={isOwnProfile} />
      ) : activeTab === "gist" ? (
        <section className="stack" data-testid="profile-gist-tab">
          {profileGistPrivate || isPrivateProfile ? (
            <div className="card stack profile-empty-state">
              <h3>Cinematic Gist is private</h3>
              <p className="muted">
                This user&apos;s privacy settings restrict access to their Cinematic Gist.
              </p>
            </div>
          ) : profileGistLoading ? (
            <div className="card">
              <p className="muted">Loading Cinematic Gist...</p>
            </div>
          ) : profileGistError ? (
            <div className="card alert alert-error section-error" role="alert">
              <span>{profileGistError}</span>
            </div>
          ) : !profileGist || !gistBody ? (
            <div className="card stack profile-empty-state">
              <h3>No Cinematic Gist yet</h3>
              <p className="muted">
                {isOwnProfile
                  ? "Generate your Cinematic Gist from your watch history and verdicts."
                  : "This user hasn't generated a Cinematic Gist yet."}
              </p>
              {isOwnProfile && (
                <div>
                  <Link to="/gist" className="button">
                    Generate My Gist
                  </Link>
                </div>
              )}
            </div>
          ) : profileGist.insufficient_activity || gistBody.status === "insufficient_activity" ? (
            <div className="card stack profile-empty-state">
              <span className="badge">Building Taste Profile</span>
              <h3>{gistBody.title || "Not enough watch history yet"}</h3>
              <p className="muted">{gistBody.punchline}</p>
            </div>
          ) : (
            <div className="card stack">
              <div className="section-header">
                <span className="badge">
                  Cinematic Personality &middot; Version {profileGist.version || 1}
                </span>
                {isOwnProfile && (
                  <Link to="/gist" className="button button-secondary">
                    Manage / Regenerate Gist
                  </Link>
                )}
              </div>

              <h2 style={{ margin: 0, fontSize: "1.6rem" }}>{gistBody.title}</h2>
              {gistBody.allegation && (
                <p style={{ margin: 0, fontWeight: 600 }}>{gistBody.allegation}</p>
              )}
              {gistBody.roast && (
                <p className="overview-text" style={{ margin: 0 }}>
                  {gistBody.roast}
                </p>
              )}

              {gistBody.allegations?.length > 0 && (
                <div className="stack-xs">
                  <h3>The Evidence Against {isOwnProfile ? "You" : displayName}</h3>
                  <ul className="gist-allegations-list">
                    {gistBody.allegations.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}

              {(gistBody.red_flags?.length > 0 || gistBody.green_flags?.length > 0) && (
                <div className="gist-insights-grid">
                  {gistBody.red_flags?.length > 0 && (
                    <div className="stack-xs">
                      <h3>Red Flags</h3>
                      <ul className="gist-allegations-list">
                        {gistBody.red_flags.map((flag, idx) => (
                          <li key={idx}>{flag}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {gistBody.green_flags?.length > 0 && (
                    <div className="stack-xs">
                      <h3>Green Flags</h3>
                      <ul className="gist-allegations-list">
                        {gistBody.green_flags.map((flag, idx) => (
                          <li key={idx}>{flag}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}

              {gistBody.obsessions?.length > 0 && (
                <div className="stack-xs">
                  <h3>Cinematic Obsessions</h3>
                  <div className="chip-row">
                    {gistBody.obsessions.map((obs, idx) => (
                      <span key={idx} className="badge">
                        {obs}
                      </span>
                    ))}
                  </div>
                </div>
              )}

              {gistBody.evidence_highlights?.length > 0 && (
                <div className="stack-xs">
                  <h3>Movie Receipts</h3>
                  <ul className="gist-allegations-list">
                    {gistBody.evidence_highlights.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}

              {gistBody.punchline && (
                <p className="overview-text" style={{ fontStyle: "italic", margin: 0 }}>
                  &ldquo;{gistBody.punchline}&rdquo;
                </p>
              )}
            </div>
          )}
        </section>
      ) : (
        <section className="stack">
          <div className="review-toolbar card">
            <div className="review-filter-pills" role="tablist" aria-label="Filter reviews by media">
              {[
                { key: "all", label: "All Reviews" },
                { key: "movie", label: "Movies" },
                { key: "tv", label: "TV Shows" },
              ].map((tab) => (
                <button
                  key={tab.key}
                  type="button"
                  role="tab"
                  aria-selected={mediaFilter === tab.key}
                  className={`filter-pill ${mediaFilter === tab.key ? "is-active" : ""}`}
                  onClick={() => setMediaFilter(tab.key)}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <div className="review-toolbar-right">
              <input
                type="search"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="Search reviews..."
                aria-label="Search within user's reviews"
                className="review-search-input"
              />
              <div className="view-toggle" role="group" aria-label="Review layout">
                <button
                  type="button"
                  className={`view-toggle-btn ${viewMode === "list" ? "is-active" : ""}`}
                  onClick={() => setViewMode("list")}
                  aria-pressed={viewMode === "list"}
                >
                  List
                </button>
                <button
                  type="button"
                  className={`view-toggle-btn ${viewMode === "grid" ? "is-active" : ""}`}
                  onClick={() => setViewMode("grid")}
                  aria-pressed={viewMode === "grid"}
                >
                  Grid
                </button>
              </div>
            </div>
          </div>

          {reviewsPrivate || isPrivateProfile ? (
            <div className="card stack profile-empty-state">
              <h3>Reviews are private</h3>
              <p className="muted">
                This user&apos;s privacy settings restrict access to their reviews.
              </p>
            </div>
          ) : reviewsLoading ? (
            <div className="stack">
              <div className="card skeleton-line skeleton-line-lg" />
              <div className="card skeleton-line skeleton-line-lg" />
            </div>
          ) : reviewsError ? (
            <div className="card alert alert-error section-error" role="alert">
              <span>{reviewsError}</span>
              <button
                type="button"
                className="button button-secondary"
                onClick={() => loadReviews({ pageToLoad: 1, append: false })}
              >
                Retry
              </button>
            </div>
          ) : reviews.length === 0 ? (
            <div className="card stack profile-empty-state">
              <h3>No reviews found</h3>
              <p className="muted">
                {debouncedSearch
                  ? "No reviews matched your search."
                  : isOwnProfile
                    ? "Explore movies and TV shows to publish your first verdict."
                    : "This user hasn't published any reviews in this category yet."}
              </p>
              {isOwnProfile && !debouncedSearch && (
                <div>
                  <Link to="/" className="button">
                    Discover Movies
                  </Link>
                </div>
              )}
            </div>
          ) : (
            <>
              <div className={viewMode === "grid" ? "reviews-grid" : "reviews-list"}>
                {reviews.map((review) => (
                  <ReviewCard
                    key={review.id}
                    review={review}
                    isOwner={isOwnProfile}
                    viewMode={viewMode}
                    liking={likingId === review.id}
                    onEdit={(rev) => {
                      setReviewFormError("");
                      setEditingReview(rev);
                    }}
                    onDelete={handleDeleteReview}
                    onToggleLike={handleToggleLike}
                    onOpenComments={(rev) => setCommentsReview(rev)}
                  />
                ))}
              </div>

              {hasMore && (
                <div className="load-more-row">
                  <button
                    type="button"
                    className="button button-secondary"
                    disabled={loadingMore}
                    onClick={() => loadReviews({ pageToLoad: page + 1, append: true })}
                  >
                    {loadingMore ? "Loading..." : "Load More"}
                  </button>
                </div>
              )}
            </>
          )}
        </section>
      )}

      {isOwnProfile && (
        <ProfileEditModal
          open={editProfileOpen}
          onClose={() => setEditProfileOpen(false)}
        />
      )}

      <ReviewFormModal
        open={Boolean(editingReview)}
        mode="edit"
        mediaTitle={editingReview?.movie_snapshot?.title || ""}
        initialReview={editingReview}
        submitting={savingReview}
        error={reviewFormError}
        onClose={() => setEditingReview(null)}
        onSubmit={handleSaveReviewEdit}
      />

      <ReviewCommentsModal
        open={Boolean(commentsReview)}
        review={commentsReview}
        onClose={() => setCommentsReview(null)}
        onCommentsChanged={(revId, delta) => {
          setReviews((prev) =>
            prev.map((r) =>
              r.id === revId
                ? { ...r, comments_count: Math.max(0, (r.comments_count || 0) + delta) }
                : r
            )
          );
        }}
      />
      <FollowListModal
        isOpen={Boolean(followModalMode)}
        mode={followModalMode || "followers"}
        userId={targetUserId}
        onClose={() => setFollowModalMode(null)}
        onFollowChange={loadProfile}
      />
    </div>
  );
}
