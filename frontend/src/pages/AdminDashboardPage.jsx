import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  fetchAdminAiStatus,
  fetchAdminAuditLogs,
  fetchAdminOverview,
  fetchAdminSettings,
  fetchAdminUserDetail,
  fetchAdminUsers,
  fetchModerationReports,
  fetchPendingQuizQuestions,
  resolveModerationReport,
  restoreAdminUser,
  reviewQuizQuestion,
  runAdminAiHealthCheck,
  suspendAdminUser,
  triggerAdminQuizBatch,
  updateAdminAiConfig,
  updateAdminSettings,
} from "../api/adminApi";
import { useAuth } from "../context/AuthContext";

const ADMIN_TABS = [
  { key: "overview", label: "Overview" },
  { key: "users", label: "Users" },
  { key: "moderation", label: "Moderation" },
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
  const [confirmSuspendUser, setConfirmSuspendUser] = useState(null);
  const [suspendReason, setSuspendReason] = useState("");

  // Moderation state
  const [reports, setReports] = useState([]);
  const [reportStatusFilter, setReportStatusFilter] = useState("open");
  const [pendingQuestions, setPendingQuestions] = useState([]);

  // AI & Settings state
  const [aiStatus, setAiStatus] = useState(null);
  const [sysSettings, setSysSettings] = useState({ registration_enabled: true, maintenance_mode: false });
  const [batchTmdbId, setBatchTmdbId] = useState("");
  const [batchTitle, setBatchTitle] = useState("");

  // Audit logs state
  const [auditLogs, setAuditLogs] = useState([]);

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
    else if (activeTab === "ai") loadAiAndSettings();
    else if (activeTab === "audit") loadAudit();
  }, [activeTab, isAdmin, loadUsers, loadModeration, loadAiAndSettings, loadAudit]);

  if (!isAdmin) {
    return (
      <div className="card stack">
        <h1>Access Restricted</h1>
        <p className="muted">
          Administrator privileges are required to view the CineMate Admin Dashboard.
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
    try {
      const res = await fetchAdminUserDetail(uid);
      setSelectedUserDetail(res);
    } catch (err) {
      setError(err?.message || "Unable to load user details.");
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

  return (
    <div className="stack-lg">
      <div className="page-header">
        <div>
          <h1>CineMate Admin Dashboard</h1>
          <p className="muted">
            Platform analytics, user &amp; content moderation, AI provider monitoring, and audit logs.
          </p>
        </div>
        <Link to="/status" className="button button-secondary">
          System Foundation Diagnostics
        </Link>
      </div>

      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}
      {actionMsg && (
        <div className="card" role="status">
          <strong>{actionMsg}</strong>
        </div>
      )}

      <nav className="profile-tabs" aria-label="Admin sections">
        {ADMIN_TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            className={`profile-tab ${activeTab === t.key ? "is-active" : ""}`}
            onClick={() => setActiveTab(t.key)}
          >
            {t.label}
          </button>
        ))}
      </nav>

      {activeTab === "overview" && (
        <section className="stack">
          {loading ? (
            <div className="card">
              <p className="muted">Loading platform overview...</p>
            </div>
          ) : overview ? (
            <div className="battle-config-grid">
              <div className="card stack-xs">
                <span className="muted">Users</span>
                <strong style={{ fontSize: "1.4rem" }}>{overview.users.total}</strong>
                <span className="muted">
                  Active ({overview.users.active_window_days}d): {overview.users.active_last_7_days} &middot;
                  Suspended: {overview.users.suspended}
                </span>
              </div>
              <div className="card stack-xs">
                <span className="muted">Activity &amp; Content</span>
                <strong style={{ fontSize: "1.4rem" }}>{overview.activity.total_states}</strong>
                <span className="muted">
                  Reviews: {overview.activity.reviews} &middot; Collections: {overview.activity.collections}
                </span>
              </div>
              <div className="card stack-xs">
                <span className="muted">Gist &amp; Quizzes</span>
                <strong style={{ fontSize: "1.4rem" }}>
                  {overview.gist.ready_count} Gists / {overview.quizzes.completed_matches} Matches
                </strong>
                <span className="muted">
                  Pending Questions: {overview.quizzes.pending_questions}
                </span>
              </div>
              <div className="card stack-xs">
                <span className="muted">AI &amp; Moderation</span>
                <strong style={{ fontSize: "1.4rem" }}>
                  Primary: {overview.ai.primary_provider}
                </strong>
                <span className="muted">
                  Gemini: {overview.ai.providers.gemini.status} &middot; Groq:{" "}
                  {overview.ai.providers.groq.status} &middot; Open Reports: {overview.moderation.open_reports}
                </span>
              </div>
            </div>
          ) : null}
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

          {selectedUserDetail && (
            <div className="card stack-xs">
              <strong>Account Inspection: @{selectedUserDetail.user.username || selectedUserDetail.user.id}</strong>
              <p className="muted" style={{ margin: 0 }}>
                Visibility: {selectedUserDetail.user.profile_visibility} &middot; Moderation events:{" "}
                {selectedUserDetail.moderation_history.length}
              </p>
            </div>
          )}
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
  );
}
