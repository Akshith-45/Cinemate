import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  fetchLeaderboard,
  fetchMonthlyChallenges,
  fetchMyAchievements,
  joinMonthlyChallenge,
  reconcileMyAchievements,
} from "../api/achievementApi";
import AchievementUnlockModal from "../components/AchievementUnlockModal";

const CATEGORY_TABS = [
  { key: "all", label: "All" },
  { key: "watching", label: "Watching" },
  { key: "genre", label: "Genres" },
  { key: "filmmaker", label: "Filmmakers" },
  { key: "social", label: "Social" },
];

const LEADERBOARD_CATEGORIES = [
  { key: "achievement_points", label: "Achievement Points" },
  { key: "unlocked_badges", label: "Unlocked Badges" },
  { key: "monthly_challenge_points", label: "Monthly Challenge Points" },
  { key: "challenges_completed", label: "Challenges Completed" },
  { key: "genre_achievements", label: "Genre Badges" },
];

export default function AchievementsPage() {
  const [achievementsData, setAchievementsData] = useState(null);
  const [achLoading, setAchLoading] = useState(true);
  const [achError, setAchError] = useState("");
  const [reconciling, setReconciling] = useState(false);

  const [catFilter, setCatFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [unlockedModalBadges, setUnlockedModalBadges] = useState([]);

  const [challengesData, setChallengesData] = useState(null);
  const [chLoading, setChLoading] = useState(true);
  const [chError, setChError] = useState("");
  const [joiningId, setJoiningId] = useState("");

  const [lbCategory, setLbCategory] = useState("achievement_points");
  const [lbScope, setLbScope] = useState("all_time");
  const [lbData, setLbData] = useState(null);
  const [lbLoading, setLbLoading] = useState(true);
  const [lbError, setLbError] = useState("");

  const loadAchievements = useCallback(async (signal) => {
    setAchLoading(true);
    setAchError("");
    try {
      const res = await fetchMyAchievements({ signal });
      if (!signal?.aborted) setAchievementsData(res);
    } catch (err) {
      if (err?.name !== "AbortError" && !signal?.aborted) {
        setAchError(err?.message || "Unable to load achievements.");
      }
    } finally {
      if (!signal?.aborted) setAchLoading(false);
    }
  }, []);

  const loadChallenges = useCallback(async (signal) => {
    setChLoading(true);
    setChError("");
    try {
      const res = await fetchMonthlyChallenges({ signal });
      if (!signal?.aborted) setChallengesData(res);
    } catch (err) {
      if (err?.name !== "AbortError" && !signal?.aborted) {
        setChError(err?.message || "Unable to load monthly challenges.");
      }
    } finally {
      if (!signal?.aborted) setChLoading(false);
    }
  }, []);

  const loadLeaderboard = useCallback(
    async (signal) => {
      setLbLoading(true);
      setLbError("");
      try {
        const res = await fetchLeaderboard(
          { category: lbCategory, scope: lbScope, page: 1, limit: 20 },
          { signal }
        );
        if (!signal?.aborted) setLbData(res);
      } catch (err) {
        if (err?.name !== "AbortError" && !signal?.aborted) {
          setLbError(err?.message || "Unable to load leaderboard.");
        }
      } finally {
        if (!signal?.aborted) setLbLoading(false);
      }
    },
    [lbCategory, lbScope]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadAchievements(controller.signal);
    loadChallenges(controller.signal);
    return () => controller.abort();
  }, [loadAchievements, loadChallenges]);

  useEffect(() => {
    const controller = new AbortController();
    loadLeaderboard(controller.signal);
    return () => controller.abort();
  }, [loadLeaderboard]);

  async function handleReconcile() {
    setReconciling(true);
    setAchError("");
    try {
      const res = await reconcileMyAchievements();
      setAchievementsData(res);
      if (res.newly_unlocked?.length > 0) {
        setUnlockedModalBadges(res.newly_unlocked);
      }
      await loadChallenges();
      await loadLeaderboard();
    } catch (err) {
      setAchError(err?.message || "Unable to sync achievements.");
    } finally {
      setReconciling(false);
    }
  }

  async function handleJoinChallenge(challengeId) {
    setJoiningId(challengeId);
    setChError("");
    try {
      await joinMonthlyChallenge(challengeId);
      await loadChallenges();
      await loadLeaderboard();
    } catch (err) {
      setChError(err?.message || "Unable to join challenge.");
    } finally {
      setJoiningId("");
    }
  }

  const filteredBadges = useMemo(() => {
    const all = achievementsData?.items || [];
    return all.filter((b) => {
      if (catFilter !== "all" && b.category !== catFilter) return false;
      if (statusFilter === "unlocked" && !b.unlocked) return false;
      if (statusFilter === "locked" && b.unlocked) return false;
      return true;
    });
  }, [achievementsData, catFilter, statusFilter]);

  const summary = achievementsData?.summary || {};
  const recentlyUnlocked = summary.recently_unlocked || [];
  const activeChallenges = challengesData?.active_challenges || [];
  const completedHistory = challengesData?.completed_history || [];

  return (
    <div className="stack-lg">
      <div className="page-header">
        <div>
          <h1>Badges, Challenges &amp; Leaderboards</h1>
          <p className="muted">
            Earn badges for genuine movie discovery, complete monthly challenges, and compare with friends.
          </p>
        </div>
        <button
          type="button"
          className="button button-secondary"
          disabled={reconciling || achLoading}
          onClick={handleReconcile}
        >
          {reconciling ? "Syncing..." : "Sync Progress"}
        </button>
      </div>

      {achError && (
        <div className="alert alert-error section-error" role="alert">
          <span>{achError}</span>
          <button type="button" className="button button-secondary" onClick={() => loadAchievements()}>
            Retry
          </button>
        </div>
      )}

      {achLoading && !achievementsData ? (
        <div className="card">
          <p className="muted">Loading achievements...</p>
        </div>
      ) : (
        <>
          <section className="achievements-overview-grid">
            <div className="card stack-xs">
              <span className="muted">Total Points</span>
              <strong className="wrapped-big-num">{summary.total_points ?? 0}</strong>
            </div>
            <div className="card stack-xs">
              <span className="muted">Unlocked Badges</span>
              <strong className="wrapped-big-num">
                {summary.unlocked_count ?? 0} / {summary.total_count ?? 0}
              </strong>
            </div>
            <div className="card stack-xs">
              <span className="muted">Completion</span>
              <strong className="wrapped-big-num">{summary.completion_percentage ?? 0}%</strong>
            </div>
          </section>

          {recentlyUnlocked.length > 0 && (
            <section className="stack-sm">
              <h2 style={{ margin: 0 }}>Recently Unlocked</h2>
              <div className="badges-grid">
                {recentlyUnlocked.map((b) => (
                  <article key={b.achievement_id} className={`card badge-card badge-tier-${b.tier}`}>
                    <div className="badge-icon-lg" aria-hidden="true">
                      {b.icon}
                    </div>
                    <div className="stack-xs">
                      <div className="row-actions" style={{ alignItems: "center" }}>
                        <strong>{b.name}</strong>
                        <span className={`badge tier-pill tier-${b.tier}`}>{b.tier}</span>
                      </div>
                      <p className="muted" style={{ margin: 0, fontSize: "0.85rem" }}>
                        +{b.points} pts
                      </p>
                    </div>
                  </article>
                ))}
              </div>
            </section>
          )}

          <section className="stack-sm">
            <div className="section-header">
              <h2 style={{ margin: 0 }}>All Achievements</h2>
              <div className="row-actions">
                <div className="pill-row" role="tablist" aria-label="Achievement categories">
                  {CATEGORY_TABS.map((t) => (
                    <button
                      key={t.key}
                      type="button"
                      role="tab"
                      aria-selected={catFilter === t.key}
                      className={`pill ${catFilter === t.key ? "pill-active" : ""}`}
                      onClick={() => setCatFilter(t.key)}
                    >
                      {t.label}
                    </button>
                  ))}
                </div>
                <select
                  aria-label="Filter by unlock state"
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                >
                  <option value="all">All States</option>
                  <option value="unlocked">Unlocked</option>
                  <option value="locked">In Progress / Locked</option>
                </select>
              </div>
            </div>

            <div className="badges-grid">
              {filteredBadges.map((b) => {
                const pct = b.target > 0 ? Math.min(100, Math.round((b.progress / b.target) * 100)) : 0;
                return (
                  <article
                    key={b.achievement_id}
                    className={`card badge-card ${b.unlocked ? `badge-tier-${b.tier}` : "badge-locked"}`}
                    data-testid={`badge-${b.achievement_id}`}
                  >
                    <div className="badge-icon-lg" aria-hidden="true">
                      {b.icon}
                    </div>
                    <div className="stack-xs" style={{ flex: 1 }}>
                      <div className="collection-card-top">
                        <strong>{b.name}</strong>
                        <span className={`badge tier-pill tier-${b.tier}`}>{b.tier}</span>
                      </div>
                      <p className="muted" style={{ margin: 0, fontSize: "0.86rem" }}>
                        {b.description}
                      </p>
                      <div className="progress-bar-track" aria-label={`${b.name} progress`}>
                        <div className="progress-bar-fill" style={{ width: `${pct}%` }} />
                      </div>
                      <div className="collection-card-top muted" style={{ fontSize: "0.8rem" }}>
                        <span>
                          {b.unlocked ? "Unlocked" : `${b.progress} / ${b.target}`}
                        </span>
                        <span>{b.points} pts</span>
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
          </section>
        </>
      )}

      <section className="stack-sm">
        <div className="section-header">
          <div>
            <h2 style={{ margin: 0 }}>
              Monthly Challenges {challengesData?.period_key ? `(${challengesData.period_key})` : ""}
            </h2>
            <p className="muted">
              Join challenges to earn bonus monthly points from verified CineMate watches and reviews.
            </p>
          </div>
        </div>

        {chError && (
          <div className="alert alert-error section-error" role="alert">
            <span>{chError}</span>
            <button type="button" className="button button-secondary" onClick={() => loadChallenges()}>
              Retry
            </button>
          </div>
        )}

        {chLoading && !challengesData ? (
          <div className="card">
            <p className="muted">Loading monthly challenges...</p>
          </div>
        ) : activeChallenges.length === 0 ? (
          <div className="card empty-state">
            <p className="muted">No active challenges right now.</p>
          </div>
        ) : (
          <div className="collections-grid">
            {activeChallenges.map((ch) => {
              const pct = ch.target > 0 ? Math.min(100, Math.round((ch.progress / ch.target) * 100)) : 0;
              return (
                <article
                  key={ch.challenge_id}
                  className="card stack-sm"
                  data-testid={`challenge-${ch.challenge_id}`}
                >
                  <div className="collection-card-top">
                    <strong>{ch.title}</strong>
                    <span className="badge">+{ch.reward_points} pts</span>
                  </div>
                  <p className="muted" style={{ margin: 0, fontSize: "0.88rem" }}>
                    {ch.description}
                  </p>
                  <div className="progress-bar-track">
                    <div className="progress-bar-fill" style={{ width: `${pct}%` }} />
                  </div>
                  <div className="collection-card-top">
                    <span className="muted" style={{ fontSize: "0.82rem" }}>
                      {ch.completed
                        ? "Completed!"
                        : ch.joined
                          ? `Progress: ${ch.progress} / ${ch.target}`
                          : `Target: ${ch.target}`}
                    </span>
                    {!ch.joined && (
                      <button
                        type="button"
                        className="button"
                        disabled={joiningId === ch.challenge_id}
                        onClick={() => handleJoinChallenge(ch.challenge_id)}
                      >
                        {joiningId === ch.challenge_id ? "Joining..." : "Join Challenge"}
                      </button>
                    )}
                  </div>
                </article>
              );
            })}
          </div>
        )}

        {completedHistory.length > 0 && (
          <div className="card stack-xs">
            <strong>Completed Challenge History</strong>
            {completedHistory.map((h) => (
              <div key={`${h.period_key}:${h.challenge_id}`} className="muted" style={{ fontSize: "0.86rem" }}>
                {h.period_key} &middot; {h.title} (+{h.points_awarded} pts)
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="stack-sm">
        <div className="section-header">
          <div>
            <h2 style={{ margin: 0 }}>Friends Leaderboard</h2>
            <p className="muted">Compare achievement and challenge progress with people you follow.</p>
          </div>
          <div className="row-actions">
            <select
              aria-label="Leaderboard category"
              value={lbCategory}
              onChange={(e) => setLbCategory(e.target.value)}
            >
              {LEADERBOARD_CATEGORIES.map((c) => (
                <option key={c.key} value={c.key}>
                  {c.label}
                </option>
              ))}
            </select>
            <select
              aria-label="Leaderboard timeframe"
              value={lbScope}
              onChange={(e) => setLbScope(e.target.value)}
            >
              <option value="all_time">All-Time</option>
              <option value="monthly">This Month</option>
            </select>
          </div>
        </div>

        {lbError && (
          <div className="alert alert-error section-error" role="alert">
            <span>{lbError}</span>
            <button type="button" className="button button-secondary" onClick={() => loadLeaderboard()}>
              Retry
            </button>
          </div>
        )}

        {lbLoading ? (
          <div className="card">
            <p className="muted">Loading leaderboard...</p>
          </div>
        ) : !lbData?.items?.length ? (
          <div className="card empty-state">
            <p className="muted">
              No leaderboard entries yet.{" "}
              <Link to="/friends" className="nav-link">
                Follow friends
              </Link>{" "}
              to compete!
            </p>
          </div>
        ) : (
          <div className="stack-xs">
            {lbData.items.map((row) => {
              const u = row.user || {};
              const name = u.username ? `@${u.username}` : u.display_name || "CineMate User";
              return (
                <div
                  key={u.id || row.rank}
                  className={`card leaderboard-row ${row.is_self ? "leaderboard-self" : ""}`}
                >
                  <div className="collection-item-main">
                    <strong className="collection-item-pos">#{row.rank}</strong>
                    <Link to={`/users/${u.id}`} className="friend-identity">
                      {u.profile_picture_url ? (
                        <img src={u.profile_picture_url} alt={name} className="friend-avatar" />
                      ) : (
                        <div className="friend-avatar friend-avatar-fallback">
                          {name[0].toUpperCase()}
                        </div>
                      )}
                      <span>
                        <strong>{name}</strong> {row.is_self ? "(You)" : ""}
                      </span>
                    </Link>
                  </div>
                  <strong>{row.score}</strong>
                </div>
              );
            })}
          </div>
        )}
      </section>

      <AchievementUnlockModal
        badges={unlockedModalBadges}
        onClose={() => setUnlockedModalBadges([])}
      />
    </div>
  );
}
