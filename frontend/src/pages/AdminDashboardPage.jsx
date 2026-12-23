import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  deleteAdminOpeningSoundCustom,
  fetchAdminAiStatus,
  fetchAdminAuditLogs,
  fetchAdminFeaturedCatalog,
  fetchAdminOverview,
  fetchAdminQuizzes,
  fetchAdminSettings,
  fetchAdminUserDetail,
  fetchAdminUsers,
  fetchModerationReports,
  fetchPendingQuizQuestions,
  inspectAdminCatalogItem,
  resolveModerationReport,
  restoreAdminUser,
  reviewQuizQuestion,
  runAdminAiHealthCheck,
  suspendAdminUser,
  triggerAdminQuizBatch,
  updateAdminAiConfig,
  updateAdminFeaturedCatalog,
  updateAdminSettings,
  updateAdminUserRole,
  uploadAdminOpeningSound,
} from "../api/adminApi";
import { useAuth } from "../context/AuthContext";
import { formatLongDate, formatNumericDate } from "../utils/dateFormat";
import { OPENING_SOUND_PRESETS, playOpeningSound } from "../utils/openingSound";

const ADMIN_TABS = [
  { key: "overview", label: "Overview" },
  { key: "users", label: "Users" },
  { key: "moderation", label: "Moderation" },
  { key: "catalog", label: "Movies & TV" },
  { key: "quizzes", label: "Quizzes" },
  { key: "ai", label: "AI & System" },
  { key: "audit", label: "Audit Logs" },
];

export default function AdminDashboardPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";

  const [activeTab, setActiveTab] = useState("overview");
  const [overview, setOverview] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [actionMsg, setActionMsg] = useState("");

  // Users state
  const [userSearch, setUserSearch] = useState("");
  const [userStatusFilter, setUserStatusFilter] = useState("");
  const [usersList, setUsersList] = useState([]);
  const [selectedUserDetail, setSelectedUserDetail] = useState(null);
  const [inspectLoading, setInspectLoading] = useState(false);
  const [inspectError, setInspectError] = useState("");
  const [inspectedUserId, setInspectedUserId] = useState("");
  const [confirmSuspendUser, setConfirmSuspendUser] = useState(null);
  const [suspendReason, setSuspendReason] = useState("");

  // Moderation state
  const [reports, setReports] = useState([]);
  const [reportStatusFilter, setReportStatusFilter] = useState("open");
  const [pendingQuestions, setPendingQuestions] = useState([]);

  // AI & Settings state
  const [aiStatus, setAiStatus] = useState(null);
  const [sysSettings, setSysSettings] = useState({
    registration_enabled: true,
    maintenance_mode: false,
    opening_sound_enabled: false,
    opening_sound_preset: "cinematic_chime",
    opening_sound_custom_url: "",
    opening_sound_custom_name: "",
    opening_sound_volume: 0.65,
    supported_sound_presets: [],
  });
  const [soundUploading, setSoundUploading] = useState(false);
  const [batchTmdbId, setBatchTmdbId] = useState("");
  const [batchTitle, setBatchTitle] = useState("");

  // Audit logs state
  const [auditLogs, setAuditLogs] = useState([]);

  // Catalog state
  const [inspectTmdbId, setInspectTmdbId] = useState("");
  const [inspectMediaType, setInspectMediaType] = useState("movie");
  const [inspectedItem, setInspectedItem] = useState(null);
  const [inspectCatalogLoading, setInspectCatalogLoading] = useState(false);
  const [inspectCatalogError, setInspectCatalogError] = useState("");
  const [hasSearchedCatalog, setHasSearchedCatalog] = useState(false);
  const catalogInspectSeqRef = useRef(0);
  const catalogAbortRef = useRef(null);
  const [featuredCatalog, setFeaturedCatalog] = useState({ editor_picks: [], talk_of_the_town: [] });

  // Quizzes state
  const [quizRooms, setQuizRooms] = useState([]);
  const [quizStatusFilter, setQuizStatusFilter] = useState("");

  const loadOverview = useCallback(async () => {
    if (!isAdmin) return;
    setLoading(true);
    setError("");
    try {
      const res = await fetchAdminOverview();
      setOverview(res.overview || null);
    } catch (err) {
      setError(err?.message || "Unable to load admin overview.");
    } finally {
      setLoading(false);
    }
  }, [isAdmin]);

  const loadUsers = useCallback(async () => {
    if (!isAdmin) return;
    try {
      const res = await fetchAdminUsers({ search: userSearch, status: userStatusFilter });
      setUsersList(res.items || []);
    } catch (err) {
      setError(err?.message || "Unable to load users.");
    }
  }, [isAdmin, userSearch, userStatusFilter]);

  const loadModeration = useCallback(async () => {
    if (!isAdmin) return;
    try {
      const [repRes, qRes] = await Promise.all([
        fetchModerationReports({ status: reportStatusFilter }),
        fetchPendingQuizQuestions(),
      ]);
      setReports(repRes.items || []);
      setPendingQuestions(qRes.items || []);
    } catch (err) {
      setError(err?.message || "Unable to load moderation queue.");
    }
  }, [isAdmin, reportStatusFilter]);

  const loadAiAndSettings = useCallback(async () => {
    if (!isAdmin) return;
    try {
      const [aiRes, setRes] = await Promise.all([fetchAdminAiStatus(), fetchAdminSettings()]);
      setAiStatus(aiRes);
      if (setRes?.settings) setSysSettings(setRes.settings);
    } catch (err) {
      setError(err?.message || "Unable to load AI & system status.");
    }
  }, [isAdmin]);

  const loadAudit = useCallback(async () => {
    if (!isAdmin) return;
    try {
      const res = await fetchAdminAuditLogs();
      setAuditLogs(res.items || []);
    } catch (err) {
      setError(err?.message || "Unable to load audit logs.");
    }
  }, [isAdmin]);

  const loadCatalog = useCallback(async () => {
    if (!isAdmin) return;
    try {
      const res = await fetchAdminFeaturedCatalog();
      setFeaturedCatalog({
        editor_picks: res.editor_picks || [],
        talk_of_the_town: res.talk_of_the_town || [],
      });
    } catch (err) {
      setError(err?.message || "Unable to load featured catalog.");
    }
  }, [isAdmin]);

  const loadQuizzes = useCallback(async () => {
    if (!isAdmin) return;
    try {
      const [roomsRes, qRes] = await Promise.all([
        fetchAdminQuizzes({ status: quizStatusFilter }),
        fetchPendingQuizQuestions(),
      ]);
      setQuizRooms(roomsRes.items || []);
      setPendingQuestions(qRes.items || []);
    } catch (err) {
      setError(err?.message || "Unable to load quiz management data.");
    }
  }, [isAdmin, quizStatusFilter]);

  useEffect(() => {
    if (!isAdmin) {
      setLoading(false);
      return;
    }
    loadOverview();
  }, [isAdmin, loadOverview]);

  useEffect(() => {
    if (!isAdmin) return;
    if (activeTab === "users") loadUsers();
    else if (activeTab === "moderation") loadModeration();
    else if (activeTab === "catalog") loadCatalog();
    else if (activeTab === "quizzes") loadQuizzes();
    else if (activeTab === "ai") loadAiAndSettings();
    else if (activeTab === "audit") loadAudit();
  }, [activeTab, isAdmin, loadUsers, loadModeration, loadCatalog, loadQuizzes, loadAiAndSettings, loadAudit]);

  if (!isAdmin) {
    return (
      <div className="card stack">
        <h1>Access Restricted</h1>
        <p className="muted">
          Administrator privileges are required to view the RAID Admin Dashboard.
        </p>
        <div>
          <Link to="/" className="button button-secondary">
            Return to Discover
          </Link>
        </div>
      </div>
    );
  }

  async function handleInspectUser(uid) {
    setInspectedUserId(uid);
    setInspectLoading(true);
    setInspectError("");
    try {
      const res = await fetchAdminUserDetail(uid);
      setSelectedUserDetail(res);
    } catch (err) {
      setSelectedUserDetail(null);
      setInspectError(err?.message || "Unable to load user details.");
    } finally {
      setInspectLoading(false);
    }
  }

  async function handleConfirmSuspend(e) {
    e.preventDefault();
    if (!confirmSuspendUser || !suspendReason.trim()) return;
    try {
      await suspendAdminUser(confirmSuspendUser.id, { reason: suspendReason.trim() });
      setActionMsg(`Suspended @${confirmSuspendUser.username || confirmSuspendUser.id}.`);
      setConfirmSuspendUser(null);
      setSuspendReason("");
      loadUsers();
      loadOverview();
    } catch (err) {
      setError(err?.message || "Unable to suspend user.");
    }
  }

  async function handleRestoreUser(u) {
    try {
      await restoreAdminUser(u.id, { reason: "Restored via Admin Dashboard" });
      setActionMsg(`Restored @${u.username || u.id}.`);
      loadUsers();
      loadOverview();
    } catch (err) {
      setError(err?.message || "Unable to restore user.");
    }
  }

  async function handleResolveReport(reportId, action) {
    try {
      await resolveModerationReport(reportId, { action, reason: `Moderated (${action})` });
      setActionMsg(`Report updated (${action}).`);
      loadModeration();
      loadOverview();
    } catch (err) {
      setError(err?.message || "Unable to resolve report.");
    }
  }

  async function handleReviewQuestion(qid, action) {
    try {
      await reviewQuizQuestion(qid, {
        action,
        reason: action === "reject" ? "Rejected by admin moderator" : "",
      });
      setActionMsg(`Question ${qid} ${action}ed.`);
      loadModeration();
      loadOverview();
    } catch (err) {
      setError(err?.message || "Unable to review question.");
    }
  }

  async function handleHealthCheck() {
    try {
      const res = await runAdminAiHealthCheck();
      setAiStatus((prev) => ({ ...(prev || {}), ai: res.ai }));
      setActionMsg("Live AI provider health check completed.");
    } catch (err) {
      setError(err?.message || "Health check failed.");
    }
  }

  async function handlePriorityChange(primary) {
    const fallback = primary === "gemini" ? "groq" : "gemini";
    try {
      await updateAdminAiConfig({ primary_provider: primary, fallback_provider: fallback });
      setActionMsg(`Primary AI provider set to ${primary} (fallback: ${fallback}).`);
      loadAiAndSettings();
    } catch (err) {
      setError(err?.message || "Unable to update AI configuration.");
    }
  }

  async function handleQuizBatch(e) {
    e.preventDefault();
    if (!batchTmdbId || !batchTitle.trim()) return;
    try {
      const res = await triggerAdminQuizBatch({
        tmdb_id: batchTmdbId,
        title: batchTitle.trim(),
        count: 3,
      });
      setActionMsg(`Generated batch for TMDB #${res.tmdb_id} (${res.approved_count} approved available).`);
      setBatchTmdbId("");
      setBatchTitle("");
      loadAiAndSettings();
    } catch (err) {
      setError(err?.message || "Unable to generate quiz batch.");
    }
  }

  async function handleToggleSetting(key) {
    try {
      const res = await updateAdminSettings({ [key]: !sysSettings[key] });
      if (res?.settings) setSysSettings(res.settings);
      setActionMsg("System setting updated.");
    } catch (err) {
      setError(err?.message || "Unable to update system setting.");
    }
  }

  async function handleUpdateOpeningSound(patch) {
    try {
      setError("");
      const res = await updateAdminSettings(patch);
      if (res?.settings) setSysSettings(res.settings);
      setActionMsg("Opening sound settings updated.");
    } catch (err) {
      setError(err?.message || "Unable to update opening sound settings.");
    }
  }

  async function handleUploadOpeningSound(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    if (file.size > 256 * 1024) {
      setError("Audio file exceeds the 256 KB maximum upload size.");
      event.target.value = "";
      return;
    }
    setSoundUploading(true);
    setError("");
    try {
      const res = await uploadAdminOpeningSound(file);
      if (res?.settings) setSysSettings(res.settings);
      setActionMsg(`Uploaded custom opening sound: ${file.name}`);
    } catch (err) {
      setError(err?.message || "Unable to upload opening sound.");
    } finally {
      setSoundUploading(false);
      event.target.value = "";
    }
  }

  async function handleRemoveCustomOpeningSound() {
    setSoundUploading(true);
    setError("");
    try {
      const res = await deleteAdminOpeningSoundCustom();
      if (res?.settings) setSysSettings(res.settings);
      setActionMsg("Removed custom opening sound and restored preset.");
    } catch (err) {
      setError(err?.message || "Unable to remove custom opening sound.");
    } finally {
      setSoundUploading(false);
    }
  }

  async function handlePreviewOpeningSound() {
    setError("");
    const result = await playOpeningSound({
      preset: sysSettings.opening_sound_preset || "cinematic_chime",
      custom_audio_url: sysSettings.opening_sound_custom_url || "",
      volume: sysSettings.opening_sound_volume ?? 0.65,
    });
    if (!result?.played) {
      setActionMsg("Preview triggered (browser audio context unavailable or blocked).");
    }
  }

  async function handleRoleChange(u, nextRole) {
    try {
      await updateAdminUserRole(u.id, {
        role: nextRole,
        reason: `Role updated to ${nextRole} via Admin Dashboard`,
      });
      setActionMsg(`Updated @${u.username || u.id} role to ${nextRole}.`);
      loadUsers();
    } catch (err) {
      setError(err?.message || "Unable to update user role.");
    }
  }

  async function handleInspectCatalog(e) {
    if (e?.preventDefault) e.preventDefault();
    const cleaned = String(inspectTmdbId || "").trim();
    if (!/^\d+$/.test(cleaned) || Number(cleaned) <= 0) {
      setInspectedItem(null);
      setHasSearchedCatalog(true);
      setInspectCatalogError("Enter a valid positive numeric TMDB ID.");
      return;
    }

    if (catalogAbortRef.current) {
      catalogAbortRef.current.abort();
    }
    const controller = new AbortController();
    catalogAbortRef.current = controller;
    const seq = ++catalogInspectSeqRef.current;

    setHasSearchedCatalog(true);
    setInspectCatalogLoading(true);
    setInspectCatalogError("");
    setInspectedItem(null);
    setError("");

    try {
      const res = await inspectAdminCatalogItem(
        {
          tmdb_id: cleaned,
          media_type: inspectMediaType,
        },
        { signal: controller.signal }
      );
      if (catalogInspectSeqRef.current !== seq || controller.signal.aborted) return;
      if (!res || !res.tmdb_id) {
        setInspectCatalogError("TMDB returned empty metadata for this title.");
        return;
      }
      setInspectedItem(res);
    } catch (err) {
      if (err?.name === "AbortError" || err?.code === "REQUEST_ABORTED" || controller.signal.aborted) {
        return;
      }
      if (catalogInspectSeqRef.current !== seq) return;
      if (err?.status === 504 || err?.code === "TMDB_TIMEOUT") {
        setInspectCatalogError("TMDB request timed out while fetching metadata. Please retry.");
      } else if (err?.status === 404 || err?.code === "NOT_FOUND") {
        setInspectCatalogError("No matching movie or TV show was found on TMDB for this ID.");
      } else if (err?.status === 429 || err?.code === "RATE_LIMITED") {
        setInspectCatalogError("TMDB rate limit reached. Wait a moment and retry.");
      } else {
        setInspectCatalogError(err?.message || "Unable to inspect TMDB metadata.");
      }
    } finally {
      if (catalogInspectSeqRef.current === seq) {
        setInspectCatalogLoading(false);
      }
    }
  }

  async function handleAddFeatured(sectionKey, item) {
    const existing = featuredCatalog[sectionKey] || [];
    if (existing.some((x) => x.tmdb_id === item.tmdb_id && x.media_type === item.media_type)) {
      return;
    }
    const nextList = [
      ...existing,
      {
        tmdb_id: item.tmdb_id,
        media_type: item.media_type,
        title: item.title,
        poster_path: item.poster_path,
        release_date: item.release_date,
      },
    ];
    try {
      const res = await updateAdminFeaturedCatalog({ [sectionKey]: nextList });
      setFeaturedCatalog({
        editor_picks: res.editor_picks || [],
        talk_of_the_town: res.talk_of_the_town || [],
      });
      setActionMsg(`Added "${item.title}" to ${sectionKey.replaceAll("_", " ")}.`);
    } catch (err) {
      setError(err?.message || "Unable to update featured catalog.");
    }
  }

  async function handleRemoveFeatured(sectionKey, tmdbId, mediaType) {
    const nextList = (featuredCatalog[sectionKey] || []).filter(
      (x) => !(x.tmdb_id === tmdbId && x.media_type === mediaType)
    );
    try {
      const res = await updateAdminFeaturedCatalog({ [sectionKey]: nextList });
      setFeaturedCatalog({
        editor_picks: res.editor_picks || [],
        talk_of_the_town: res.talk_of_the_town || [],
      });
      setActionMsg("Removed title from curated list.");
    } catch (err) {
      setError(err?.message || "Unable to update featured catalog.");
    }
  }

  return (
    <div className="admin-shell">
      <aside className="admin-sidebar card stack-sm" aria-label="Admin navigation">
        <div className="stack-xs" style={{ paddingBottom: "0.75rem", borderBottom: "1px solid var(--cm-border)" }}>
          <span className="badge">Administration</span>
          <strong style={{ fontSize: "1.1rem" }}>RAID Console</strong>
          <span className="muted" style={{ fontSize: "0.8rem" }}>
            Signed in as @{user?.username || "admin"}
          </span>
        </div>

        <nav className="admin-nav" aria-label="Admin sections">
          {ADMIN_TABS.map((t) => (
            <button
              key={t.key}
              type="button"
              className={`admin-nav-btn ${activeTab === t.key ? "is-active" : ""}`}
              onClick={() => setActiveTab(t.key)}
            >
              {t.label}
            </button>
          ))}
        </nav>

        <div style={{ paddingTop: "0.75rem", borderTop: "1px solid var(--cm-border)" }} className="stack-xs">
          <Link
            to="/admin/integrations"
            className="button"
            style={{ width: "100%", textAlign: "center" }}
          >
            API &amp; Integrations
          </Link>
          <button
            type="button"
            className="button button-secondary"
            style={{ width: "100%", textAlign: "center" }}
            onClick={() => setActiveTab("ai")}
          >
            System Health &amp; AI
          </button>
        </div>
      </aside>

      <div className="admin-main stack-lg">
        <div className="page-header">
          <div>
            <h1>RAID Admin Dashboard</h1>
            <p className="muted">
              Platform analytics, user &amp; content moderation, catalog curation, AI monitoring, and audit logs.
            </p>
          </div>
          <button
            type="button"
            className="button button-secondary"
            onClick={() => setActiveTab("ai")}
          >
            System Health &amp; AI
          </button>
        </div>

        {error && (
          <div className="alert alert-error" role="alert">
            {error}
          </div>
        )}
        {actionMsg && (
          <div className="alert alert-success" role="status">
            <strong>{actionMsg}</strong>
          </div>
        )}

      {activeTab === "overview" && (
        <section className="stack-lg" aria-label="RAID Analytics Overview">
          {loading ? (
            <div className="card">
              <p className="muted">Loading RAID analytics...</p>
            </div>
          ) : overview ? (
            <>
              <div className="battle-config-grid">
                <div className="card stack-xs">
                  <span className="muted">Registered Users</span>
                  <strong style={{ fontSize: "1.6rem" }}>{overview.users?.total ?? 0}</strong>
                  <span className="muted" style={{ fontSize: "0.84rem" }}>
                    Active accounts: {overview.users?.active_accounts ?? (overview.users?.total ?? 0) - (overview.users?.suspended ?? 0)} &middot; Suspended: {overview.users?.suspended ?? 0}
                  </span>
                </div>

                <div className="card stack-xs">
                  <span className="muted">Active Users ({overview.users?.active_window_days ?? 7}d)</span>
                  <strong style={{ fontSize: "1.6rem" }}>{overview.users?.active_last_7_days ?? 0}</strong>
                  <span className="muted" style={{ fontSize: "0.84rem" }}>
                    Active sessions: {overview.users?.active_sessions ?? 0}
                  </span>
                </div>

                <div className="card stack-xs">
                  <span className="muted">User-Submitted Ratings</span>
                  <strong style={{ fontSize: "1.6rem" }}>{overview.ratings?.total ?? 0}</strong>
                  <span className="muted" style={{ fontSize: "0.84rem" }}>
                    Movies: {overview.ratings?.movie_ratings ?? 0} &middot; TV: {overview.ratings?.tv_ratings ?? 0}
                  </span>
                </div>

                <div className="card stack-xs">
                  <span className="muted">Reviews</span>
                  <strong style={{ fontSize: "1.6rem" }}>{overview.activity?.reviews ?? 0}</strong>
                  <span className="muted" style={{ fontSize: "0.84rem" }}>
                    Comments: {overview.activity?.review_comments ?? 0}
                  </span>
                </div>

                <div className="card stack-xs">
                  <span className="muted">Avg RAID Rating</span>
                  <strong style={{ fontSize: "1.6rem" }}>
                    {typeof overview.ratings?.average === "number"
                      ? `${overview.ratings.average.toFixed(2)} / 10`
                      : "No ratings yet"}
                  </strong>
                  <span className="muted" style={{ fontSize: "0.84rem" }}>
                    {typeof overview.ratings?.movie_average === "number"
                      ? `Movies avg: ${overview.ratings.movie_average.toFixed(2)} / 10`
                      : "Calculated from RAID user ratings only"}
                  </span>
                </div>
              </div>

              <div className="card stack-sm">
                <div className="section-header">
                  <div>
                    <h2 style={{ margin: 0, fontSize: "1.1rem" }}>User Activity &amp; Engagement</h2>
                    <p className="muted" style={{ margin: "0.15rem 0 0", fontSize: "0.84rem" }}>
                      Aggregated directly from RAID watch, watchlist, review, and feedback records.
                    </p>
                  </div>
                </div>
                <div className="battle-config-grid">
                  <div className="stack-xs">
                    <span className="muted" style={{ fontSize: "0.82rem" }}>Watched Titles</span>
                    <strong style={{ fontSize: "1.2rem" }}>{overview.activity?.watched_titles ?? 0}</strong>
                  </div>
                  <div className="stack-xs">
                    <span className="muted" style={{ fontSize: "0.82rem" }}>Watchlist Saves</span>
                    <strong style={{ fontSize: "1.2rem" }}>{overview.activity?.watchlist_titles ?? 0}</strong>
                  </div>
                  <div className="stack-xs">
                    <span className="muted" style={{ fontSize: "0.82rem" }}>Liked Titles</span>
                    <strong style={{ fontSize: "1.2rem" }}>{overview.activity?.liked_titles ?? 0}</strong>
                  </div>
                  <div className="stack-xs">
                    <span className="muted" style={{ fontSize: "0.82rem" }}>Activity Events</span>
                    <strong style={{ fontSize: "1.2rem" }}>{overview.activity?.activity_events ?? overview.activity?.total_states ?? 0}</strong>
                  </div>
                  <div className="stack-xs">
                    <span className="muted" style={{ fontSize: "0.82rem" }}>Recommendation Feedback</span>
                    <strong style={{ fontSize: "1.2rem" }}>{overview.activity?.recommendation_feedback ?? 0}</strong>
                  </div>
                </div>
              </div>

              <div className="card stack-sm">
                <div className="section-header">
                  <div>
                    <h2 style={{ margin: 0, fontSize: "1.1rem" }}>Most-Rated Movies (RAID Users)</h2>
                    <p className="muted" style={{ margin: "0.15rem 0 0", fontSize: "0.84rem" }}>
                      Ranked strictly by RAID user rating count and internal average rating.
                    </p>
                  </div>
                </div>

                {Array.isArray(overview.ratings?.most_rated_movies) &&
                overview.ratings.most_rated_movies.length > 0 ? (
                  <div className="table-wrap">
                    <table className="admin-table" style={{ width: "100%", borderCollapse: "collapse" }}>
                      <thead>
                        <tr style={{ textAlign: "left", borderBottom: "1px solid var(--cm-border)" }}>
                          <th style={{ padding: "0.55rem 0.4rem" }}>#</th>
                          <th style={{ padding: "0.55rem 0.4rem" }}>Movie</th>
                          <th style={{ padding: "0.55rem 0.4rem" }}>User Ratings</th>
                          <th style={{ padding: "0.55rem 0.4rem" }}>Avg RAID Rating</th>
                        </tr>
                      </thead>
                      <tbody>
                        {overview.ratings.most_rated_movies.map((m, idx) => (
                          <tr key={m.tmdb_id} style={{ borderBottom: "1px solid rgba(255,255,255,0.06)" }}>
                            <td style={{ padding: "0.55rem 0.4rem" }}>{idx + 1}</td>
                            <td style={{ padding: "0.55rem 0.4rem" }}>
                              <strong>{m.title}</strong>
                            </td>
                            <td style={{ padding: "0.55rem 0.4rem" }}>{m.rating_count}</td>
                            <td style={{ padding: "0.55rem 0.4rem" }}>{m.average_rating.toFixed(2)} / 10</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p className="muted" style={{ margin: 0 }}>
                    No user-submitted movie ratings yet.
                  </p>
                )}
              </div>

              {overview.ai?.primary_provider && (
                <p className="muted" style={{ fontSize: "0.8rem", margin: 0 }}>
                  System AI: Primary: {overview.ai.primary_provider} &middot; Fallback: {overview.ai.fallback_provider}
                </p>
              )}
            </>
          ) : (
            <div className="card">
              <p className="muted">No analytics data available.</p>
            </div>
          )}
        </section>
      )}

      {activeTab === "users" && (
        <section className="stack">
          <div className="card row-actions">
            <input
              type="search"
              value={userSearch}
              onChange={(e) => setUserSearch(e.target.value)}
              placeholder="Search username, display name, or email..."
              aria-label="Search users"
            />
            <select
              aria-label="Filter user status"
              value={userStatusFilter}
              onChange={(e) => setUserStatusFilter(e.target.value)}
            >
              <option value="">All Statuses</option>
              <option value="active">Active</option>
              <option value="suspended">Suspended</option>
            </select>
            <button type="button" className="button button-secondary" onClick={loadUsers}>
              Search
            </button>
          </div>

          {confirmSuspendUser && (
            <form className="card stack-sm" onSubmit={handleConfirmSuspend}>
              <strong>Confirm Suspension: @{confirmSuspendUser.username || confirmSuspendUser.id}</strong>
              <input
                type="text"
                value={suspendReason}
                onChange={(e) => setSuspendReason(e.target.value)}
                placeholder="Reason for suspension (required)..."
                aria-label="Suspension reason"
                required
              />
              <div className="row-actions">
                <button type="submit" className="button">
                  Confirm Suspend
                </button>
                <button
                  type="button"
                  className="button button-secondary"
                  onClick={() => setConfirmSuspendUser(null)}
                >
                  Cancel
                </button>
              </div>
            </form>
          )}

          {(inspectLoading || inspectError || selectedUserDetail) && (
            <div className="card stack" data-testid="admin-user-inspection">
              <div className="section-header">
                <div>
                  <h3 style={{ margin: 0 }}>
                    {selectedUserDetail
                      ? `Account Inspection: @${selectedUserDetail.user?.username || selectedUserDetail.user?.id}`
                      : "Account Inspection"}
                  </h3>
                  <p className="muted" style={{ margin: "0.2rem 0 0", fontSize: "0.84rem" }}>
                    Read-only administrative view of account metadata, status, and RAID activity.
                  </p>
                </div>
                <button
                  type="button"
                  className="button button-secondary"
                  onClick={() => {
                    setSelectedUserDetail(null);
                    setInspectError("");
                    setInspectedUserId("");
                  }}
                >
                  Close
                </button>
              </div>

              {inspectLoading ? (
                <p className="muted" role="status" style={{ margin: 0 }}>
                  Loading account details...
                </p>
              ) : inspectError ? (
                <div className="alert alert-error section-error" role="alert">
                  <span>{inspectError}</span>
                  {inspectedUserId && (
                    <button
                      type="button"
                      className="button button-secondary"
                      onClick={() => handleInspectUser(inspectedUserId)}
                    >
                      Retry
                    </button>
                  )}
                </div>
              ) : selectedUserDetail?.user ? (
                <>
                  <div className="cm-integration-meta">
                    <div>
                      <span className="muted">Display Name</span>
                      <strong>{selectedUserDetail.user.display_name || "—"}</strong>
                    </div>
                    <div>
                      <span className="muted">Email</span>
                      <strong>{selectedUserDetail.user.email || "—"}</strong>
                    </div>
                    <div>
                      <span className="muted">Role</span>
                      <strong>{selectedUserDetail.user.role || "user"}</strong>
                    </div>
                    <div>
                      <span className="muted">Account Status</span>
                      <strong>{selectedUserDetail.user.account_status || "active"}</strong>
                    </div>
                    <div>
                      <span className="muted">Registered</span>
                      <strong>
                        {selectedUserDetail.user.created_at
                          ? formatLongDate(selectedUserDetail.user.created_at, "Unknown")
                          : "Unknown"}
                      </strong>
                    </div>
                    <div>
                      <span className="muted">Profile Visibility</span>
                      <strong>{selectedUserDetail.user.profile_visibility || "public"}</strong>
                    </div>
                  </div>

                  {selectedUserDetail.user.suspension_reason && (
                    <div className="alert alert-error" style={{ fontSize: "0.84rem" }}>
                      Suspension reason: {selectedUserDetail.user.suspension_reason}
                    </div>
                  )}

                  {selectedUserDetail.activity_summary && (
                    <div className="battle-config-grid">
                      <div className="stack-xs">
                        <span className="muted" style={{ fontSize: "0.8rem" }}>Watched</span>
                        <strong>{selectedUserDetail.activity_summary.watched_count ?? 0}</strong>
                      </div>
                      <div className="stack-xs">
                        <span className="muted" style={{ fontSize: "0.8rem" }}>Watchlist</span>
                        <strong>{selectedUserDetail.activity_summary.watchlist_count ?? 0}</strong>
                      </div>
                      <div className="stack-xs">
                        <span className="muted" style={{ fontSize: "0.8rem" }}>Ratings</span>
                        <strong>{selectedUserDetail.activity_summary.ratings_count ?? 0}</strong>
                      </div>
                      <div className="stack-xs">
                        <span className="muted" style={{ fontSize: "0.8rem" }}>Reviews</span>
                        <strong>{selectedUserDetail.activity_summary.reviews_count ?? 0}</strong>
                      </div>
                      <div className="stack-xs">
                        <span className="muted" style={{ fontSize: "0.8rem" }}>Collections</span>
                        <strong>{selectedUserDetail.activity_summary.collections_count ?? 0}</strong>
                      </div>
                      <div className="stack-xs">
                        <span className="muted" style={{ fontSize: "0.8rem" }}>Active Sessions</span>
                        <strong>{selectedUserDetail.activity_summary.active_sessions ?? 0}</strong>
                      </div>
                    </div>
                  )}

                  <div className="stack-xs">
                    <strong style={{ fontSize: "0.9rem" }}>Moderation History</strong>
                    {Array.isArray(selectedUserDetail.moderation_history) &&
                    selectedUserDetail.moderation_history.length > 0 ? (
                      <ul className="gist-allegations-list">
                        {selectedUserDetail.moderation_history.map((evt) => (
                          <li key={evt.id}>
                            <strong>{evt.action}</strong> &middot; {evt.reason || "No reason"} (
                            {formatNumericDate(evt.created_at, "Recent")})
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="muted" style={{ margin: 0, fontSize: "0.85rem" }}>
                        No moderation events recorded for this account.
                      </p>
                    )}
                  </div>
                </>
              ) : null}
            </div>
          )}

          <div className="stack-xs">
            {usersList.length === 0 ? (
              <div className="card empty-state">
                <p className="muted">No matching users found.</p>
              </div>
            ) : (
              usersList.map((u) => (
                <div key={u.id} className="card section-header">
                  <div>
                    <strong>
                      {u.display_name || "Member"} {u.username ? `(@${u.username})` : ""}
                    </strong>
                    <div className="muted" style={{ fontSize: "0.84rem" }}>
                      {u.email} &middot; Role: {u.role} &middot; Status: <strong>{u.account_status}</strong>
                    </div>
                  </div>
                  <div className="row-actions">
                    <button
                      type="button"
                      className="button button-secondary"
                      onClick={() => handleInspectUser(u.id)}
                    >
                      Inspect
                    </button>
                    {u.id !== user?.id && (
                      <button
                        type="button"
                        className="button button-secondary"
                        onClick={() =>
                          handleRoleChange(u, u.role === "admin" ? "user" : "admin")
                        }
                      >
                        {u.role === "admin" ? "Demote to User" : "Promote Admin"}
                      </button>
                    )}
                    {u.role !== "admin" &&
                      (u.account_status === "suspended" ? (
                        <button type="button" className="button" onClick={() => handleRestoreUser(u)}>
                          Restore
                        </button>
                      ) : (
                        <button
                          type="button"
                          className="button button-secondary"
                          onClick={() => {
                            setConfirmSuspendUser(u);
                            setSuspendReason("");
                          }}
                        >
                          Suspend
                        </button>
                      ))}
                  </div>
                </div>
              ))
            )}
          </div>
        </section>
      )}

      {activeTab === "moderation" && (
        <section className="stack">
          <div className="section-header">
            <h2 style={{ margin: 0 }}>Content Reports</h2>
            <select
              aria-label="Filter report status"
              value={reportStatusFilter}
              onChange={(e) => setReportStatusFilter(e.target.value)}
            >
              <option value="open">Open</option>
              <option value="resolved">Resolved</option>
              <option value="dismissed">Dismissed</option>
            </select>
          </div>
          {reports.length === 0 ? (
            <div className="card empty-state">
              <p className="muted">No reports in this filter.</p>
            </div>
          ) : (
            reports.map((r) => (
              <div key={r.id} className="card section-header">
                <div>
                  <strong>
                    [{r.target_type}] {r.reason}
                  </strong>
                  <div className="muted" style={{ fontSize: "0.84rem" }}>
                    Target: {r.target_id} &middot; Status: {r.status}
                  </div>
                </div>
                {r.status === "open" && (
                  <div className="row-actions">
                    <button
                      type="button"
                      className="button"
                      onClick={() =>
                        handleResolveReport(r.id, r.target_type === "profile" ? "clear_bio" : "remove_content")
                      }
                    >
                      {r.target_type === "profile" ? "Clear Bio" : "Remove Content"}
                    </button>
                    <button
                      type="button"
                      className="button button-secondary"
                      onClick={() => handleResolveReport(r.id, "dismiss")}
                    >
                      Dismiss
                    </button>
                  </div>
                )}
              </div>
            ))
          )}

          <h2 style={{ margin: 0 }}>Pending Quiz Questions ({pendingQuestions.length})</h2>
          {pendingQuestions.length === 0 ? (
            <div className="card empty-state">
              <p className="muted">No pending quiz questions awaiting moderation.</p>
            </div>
          ) : (
            pendingQuestions.map((q) => (
              <div key={q.question_id} className="card stack-xs">
                <div className="section-header">
                  <strong>
                    {q.movie_title}: {q.question_text}
                  </strong>
                  <span className="badge">{q.source}</span>
                </div>
                <p className="muted" style={{ margin: 0 }}>
                  Evidence: {q.evidence || "None provided"}
                </p>
                <div className="row-actions">
                  <button
                    type="button"
                    className="button"
                    onClick={() => handleReviewQuestion(q.question_id, "approve")}
                  >
                    Approve
                  </button>
                  <button
                    type="button"
                    className="button button-secondary"
                    onClick={() => handleReviewQuestion(q.question_id, "reject")}
                  >
                    Reject
                  </button>
                </div>
              </div>
            ))
          )}
        </section>
      )}

      {activeTab === "catalog" && (
        <section className="stack">
          <form className="card row-actions" onSubmit={handleInspectCatalog}>
            <input
              type="number"
              value={inspectTmdbId}
              onChange={(e) => setInspectTmdbId(e.target.value)}
              placeholder="TMDB ID (e.g. 27205)"
              aria-label="Inspect TMDB ID"
              required
            />
            <select
              aria-label="Media type"
              value={inspectMediaType}
              onChange={(e) => setInspectMediaType(e.target.value)}
            >
              <option value="movie">Movie</option>
              <option value="tv">TV Show</option>
            </select>
            <button type="submit" className="button" disabled={inspectCatalogLoading}>
              {inspectCatalogLoading ? "Inspecting..." : "Inspect Metadata"}
            </button>
          </form>

          {inspectCatalogLoading ? (
            <div className="card" role="status" aria-busy="true">
              <p className="muted" style={{ margin: 0 }}>
                Fetching TMDB metadata and local RAID stats...
              </p>
            </div>
          ) : inspectCatalogError ? (
            <div className="alert alert-error section-error" role="alert">
              <span>{inspectCatalogError}</span>
              <button
                type="button"
                className="button button-secondary"
                onClick={() => handleInspectCatalog()}
              >
                Retry
              </button>
            </div>
          ) : inspectedItem ? (
            <div className="card stack-sm" data-testid="admin-catalog-inspection">
              <div className="section-header">
                <div>
                  <strong>{inspectedItem.title}</strong> ({inspectedItem.media_type.toUpperCase()} #{inspectedItem.tmdb_id})
                  <div className="muted" style={{ fontSize: "0.84rem" }}>
                    Release: {formatNumericDate(inspectedItem.release_date, "TBA")} &middot; Status: {inspectedItem.status || "—"} &middot;
                    TMDB ★ {typeof inspectedItem.vote_average === "number" ? inspectedItem.vote_average.toFixed(1) : "—"}
                  </div>
                </div>
                <div className="row-actions">
                  <button
                    type="button"
                    className="button button-secondary"
                    onClick={() => handleAddFeatured("editor_picks", inspectedItem)}
                  >
                    + Editor&apos;s Picks
                  </button>
                  <button
                    type="button"
                    className="button button-secondary"
                    onClick={() => handleAddFeatured("talk_of_the_town", inspectedItem)}
                  >
                    + Talk of the Town
                  </button>
                  <button
                    type="button"
                    className="button button-secondary"
                    onClick={() => {
                      setInspectedItem(null);
                      setInspectCatalogError("");
                      setHasSearchedCatalog(false);
                    }}
                  >
                    Clear
                  </button>
                </div>
              </div>
              <div className="muted" style={{ fontSize: "0.85rem" }}>
                Watched: {inspectedItem.local_stats?.watched_count ?? 0} &middot; Watchlist:{" "}
                {inspectedItem.local_stats?.watchlist_count ?? 0} &middot; Reviews:{" "}
                {inspectedItem.local_stats?.reviews_count ?? 0} &middot; Approved Quiz Questions:{" "}
                {inspectedItem.local_stats?.approved_quiz_questions ?? 0}
              </div>
            </div>
          ) : !hasSearchedCatalog ? (
            <div className="card empty-state">
              <p className="muted" style={{ margin: 0 }}>
                Enter a TMDB ID and click Inspect Metadata to preview title details and local RAID stats.
              </p>
            </div>
          ) : null}

          <div className="battle-config-grid">
            {[
              { key: "editor_picks", label: "Editor's Picks" },
              { key: "talk_of_the_town", label: "Talk of the Town" },
            ].map((sec) => (
              <div key={sec.key} className="card stack-sm">
                <h2 style={{ margin: 0 }}>{sec.label} ({featuredCatalog[sec.key]?.length || 0})</h2>
                {(featuredCatalog[sec.key] || []).length === 0 ? (
                  <p className="muted">No custom titles pinned yet. Inspect a TMDB ID above to pin titles.</p>
                ) : (
                  featuredCatalog[sec.key].map((item) => (
                    <div key={`${item.media_type}:${item.tmdb_id}`} className="section-header">
                      <span>
                        <strong>{item.title}</strong> ({item.media_type.toUpperCase()} #{item.tmdb_id})
                      </span>
                      <button
                        type="button"
                        className="button button-secondary"
                        onClick={() => handleRemoveFeatured(sec.key, item.tmdb_id, item.media_type)}
                      >
                        Remove
                      </button>
                    </div>
                  ))
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      {activeTab === "quizzes" && (
        <section className="stack">
          <div className="section-header">
            <h2 style={{ margin: 0 }}>Quiz Rooms ({quizRooms.length})</h2>
            <select
              aria-label="Filter quiz status"
              value={quizStatusFilter}
              onChange={(e) => setQuizStatusFilter(e.target.value)}
            >
              <option value="">All Rooms</option>
              <option value="lobby">Lobby</option>
              <option value="active">Active</option>
              <option value="completed">Completed</option>
              <option value="cancelled">Cancelled</option>
            </select>
          </div>
          {quizRooms.length === 0 ? (
            <div className="card empty-state">
              <p className="muted">No quiz rooms found for this filter.</p>
            </div>
          ) : (
            quizRooms.map((room) => (
              <div key={room.id} className="card section-header">
                <div>
                  <strong>Room {room.room_code}</strong> &middot; {room.selected_movies.join(", ") || "Movies"}
                  <div className="muted" style={{ fontSize: "0.84rem" }}>
                    {room.question_count} questions &middot; {room.round_duration_seconds}s/round &middot;{" "}
                    {room.participant_count} players
                  </div>
                </div>
                <span className="badge">{room.status}</span>
              </div>
            ))
          )}
        </section>
      )}

      {activeTab === "ai" && aiStatus && (
        <section className="stack">
          <div className="card section-header">
            <div>
              <strong>AI Provider Priority</strong>
              <div className="muted" style={{ fontSize: "0.85rem" }}>
                Primary: {aiStatus.ai.primary_provider} &middot; Fallback: {aiStatus.ai.fallback_provider} &middot;
                Fallbacks triggered: {aiStatus.ai.tasks.fallback_count}
              </div>
            </div>
            <div className="row-actions">
              <button
                type="button"
                className="button button-secondary"
                onClick={() => handlePriorityChange("gemini")}
              >
                Use Gemini Primary
              </button>
              <button
                type="button"
                className="button button-secondary"
                onClick={() => handlePriorityChange("groq")}
              >
                Use Groq Primary
              </button>
              <button type="button" className="button" onClick={handleHealthCheck}>
                Run Health Check
              </button>
            </div>
          </div>

          <div className="battle-config-grid">
            {["gemini", "groq"].map((pname) => {
              const p = aiStatus.ai.providers[pname];
              return (
                <div key={pname} className="card stack-xs">
                  <div className="section-header">
                    <strong style={{ textTransform: "capitalize" }}>{pname}</strong>
                    <span className="badge">{p.status}</span>
                  </div>
                  <span className="muted">
                    Requests: {p.requests} (OK: {p.successes}, Fail: {p.failures})
                  </span>
                  <span className="muted">
                    Avg Latency: {p.avg_latency_ms !== null ? `${p.avg_latency_ms} ms` : "—"}
                  </span>
                </div>
              );
            })}
          </div>

          <form className="card row-actions" onSubmit={handleQuizBatch}>
            <input
              type="number"
              value={batchTmdbId}
              onChange={(e) => setBatchTmdbId(e.target.value)}
              placeholder="TMDB Movie ID"
              aria-label="Batch TMDB Movie ID"
            />
            <input
              type="text"
              value={batchTitle}
              onChange={(e) => setBatchTitle(e.target.value)}
              placeholder="Movie Title"
              aria-label="Batch Movie Title"
            />
            <button type="submit" className="button">
              Generate Quiz Batch
            </button>
          </form>

          <div className="card row-actions">
            <button
              type="button"
              className="button button-secondary"
              onClick={() => handleToggleSetting("registration_enabled")}
            >
              Registration: {sysSettings.registration_enabled ? "Enabled" : "Disabled"}
            </button>
            <button
              type="button"
              className="button button-secondary"
              onClick={() => handleToggleSetting("maintenance_mode")}
            >
              Maintenance Mode: {sysSettings.maintenance_mode ? "On" : "Off"}
            </button>
          </div>

          <div className="card stack-xs">
            <h3 className="card-title">Application Opening Sound</h3>
            <p className="muted">
              Configure the optional opening sound played once per user session when RAID loads.
            </p>
            <div className="row-actions">
              <button
                type="button"
                className="button button-secondary"
                onClick={() => handleToggleSetting("opening_sound_enabled")}
              >
                Opening Sound: {sysSettings.opening_sound_enabled ? "Enabled" : "Disabled"}
              </button>

              <label className="field" style={{ minWidth: "200px" }}>
                <span>Sound Preset</span>
                <select
                  aria-label="Opening Sound Preset"
                  value={sysSettings.opening_sound_preset || "cinematic_chime"}
                  onChange={(e) =>
                    setSysSettings((prev) => ({
                      ...prev,
                      opening_sound_preset: e.target.value,
                    }))
                  }
                >
                  {(sysSettings.supported_sound_presets?.length
                    ? sysSettings.supported_sound_presets
                    : OPENING_SOUND_PRESETS
                  ).map((preset) => (
                    <option key={preset.id} value={preset.id}>
                      {preset.label}
                    </option>
                  ))}
                  {sysSettings.opening_sound_custom_url && (
                    <option value="custom">
                      Custom Audio ({sysSettings.opening_sound_custom_name || "Uploaded"})
                    </option>
                  )}
                </select>
              </label>

              <label className="field" style={{ minWidth: "160px" }}>
                <span>
                  Volume ({Math.round((sysSettings.opening_sound_volume ?? 0.65) * 100)}%)
                </span>
                <input
                  type="range"
                  min={0}
                  max={1}
                  step={0.05}
                  aria-label="Opening Sound Volume"
                  value={sysSettings.opening_sound_volume ?? 0.65}
                  onChange={(e) =>
                    setSysSettings((prev) => ({
                      ...prev,
                      opening_sound_volume: Number(e.target.value),
                    }))
                  }
                />
              </label>

              <button
                type="button"
                className="button button-secondary"
                onClick={handlePreviewOpeningSound}
              >
                Preview Sound
              </button>

              <button
                type="button"
                className="button"
                onClick={() =>
                  handleUpdateOpeningSound({
                    opening_sound_enabled: Boolean(sysSettings.opening_sound_enabled),
                    opening_sound_preset: sysSettings.opening_sound_preset || "cinematic_chime",
                    opening_sound_volume: Number(sysSettings.opening_sound_volume ?? 0.65),
                  })
                }
              >
                Save Sound Settings
              </button>
            </div>

            <div className="row-actions">
              <label className="field">
                <span>
                  {sysSettings.opening_sound_custom_url
                    ? "Replace Custom Audio (.mp3, .wav, .ogg, max 256 KB)"
                    : "Upload Custom Audio (.mp3, .wav, .ogg, max 256 KB)"}
                </span>
                <input
                  type="file"
                  accept=".mp3,.wav,.ogg,audio/mpeg,audio/wav,audio/ogg"
                  aria-label="Upload Custom Opening Sound"
                  disabled={soundUploading}
                  onChange={handleUploadOpeningSound}
                />
              </label>
              {sysSettings.opening_sound_custom_url && (
                <button
                  type="button"
                  className="button button-secondary"
                  disabled={soundUploading}
                  onClick={handleRemoveCustomOpeningSound}
                >
                  Remove Custom Audio ({sysSettings.opening_sound_custom_name || "Custom"})
                </button>
              )}
            </div>
          </div>
        </section>
      )}

      {activeTab === "audit" && (
        <section className="stack-xs">
          {auditLogs.length === 0 ? (
            <div className="card empty-state">
              <p className="muted">No administrative audit entries recorded yet.</p>
            </div>
          ) : (
            auditLogs.map((log) => (
              <div key={log.id} className="card section-header">
                <div>
                  <strong>{log.action}</strong> &middot; {log.target_type} ({log.target_id})
                  {log.reason && (
                    <div className="muted" style={{ fontSize: "0.84rem" }}>
                      Reason: {log.reason}
                    </div>
                  )}
                </div>
                <span className="muted" style={{ fontSize: "0.82rem" }}>
                  by @{log.admin_username || log.admin_id}
                </span>
              </div>
            ))
          )}
        </section>
      )}
      </div>
    </div>
  );
}
