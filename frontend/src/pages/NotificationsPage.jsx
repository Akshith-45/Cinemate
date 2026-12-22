import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  fetchNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from "../api/notificationApi";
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

function publishUnreadCount(count) {
  window.dispatchEvent(
    new CustomEvent("cinemate:notifications-updated", {
      detail: { unreadCount: count },
    })
  );
}

export default function NotificationsPage({ onUnreadCountChange = null }) {
  const navigate = useNavigate();
  const [items, setItems] = useState([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadNotifications = useCallback(
    async (pageNum = 1, signal) => {
      setLoading(true);
      setError("");
      try {
        const res = await fetchNotifications({ page: pageNum, limit: 20 }, { signal });
        if (signal?.aborted) return;
        setItems((prev) => (pageNum === 1 ? res.items || [] : [...prev, ...(res.items || [])]));
        setUnreadCount(Number(res.unread_count || 0));
        setHasNext(Boolean(res.has_next));
        setPage(pageNum);
        if (onUnreadCountChange) onUnreadCountChange(Number(res.unread_count || 0));
      } catch (err) {
        if (err?.name !== "AbortError" && !signal?.aborted) {
          setError(err?.message || "Unable to load notifications.");
        }
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [onUnreadCountChange]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadNotifications(1, controller.signal);
    return () => controller.abort();
  }, [loadNotifications]);

  async function handleMarkAllRead() {
    try {
      await markAllNotificationsRead();
      setItems((prev) => prev.map((it) => ({ ...it, is_read: true })));
      setUnreadCount(0);
      if (onUnreadCountChange) onUnreadCountChange(0);
      publishUnreadCount(0);
    } catch (err) {
      setError(err?.message || "Unable to mark all notifications as read.");
    }
  }

  async function handleOpenNotification(notif) {
    if (!notif.is_read) {
      try {
        const res = await markNotificationRead(notif.id);
        setItems((prev) => prev.map((it) => (it.id === notif.id ? { ...it, is_read: true } : it)));
        const nextUnread = Number(res.unread_count ?? Math.max(0, unreadCount - 1));
        setUnreadCount(nextUnread);
        if (onUnreadCountChange) onUnreadCountChange(nextUnread);
        publishUnreadCount(nextUnread);
        publishUnreadCount(nextUnread);
      } catch {
        // Still allow navigation
      }
    }

    if (notif.related_resource_type === "quiz_room" && notif.related_resource_id) {
      navigate(`/battles/${notif.related_resource_id}`);
      return;
    }
    if (notif.related_resource_type === "achievement" || notif.related_resource_type === "challenge") {
      navigate("/achievements");
      return;
    }
    if (notif.related_resource_type === "user" && notif.related_resource_id) {
      navigate(`/users/${notif.related_resource_id}`);
      return;
    }
    if (
      (notif.notification_type === "review_commented" || notif.notification_type === "review_liked") &&
      notif.related_resource_type === "review" &&
      notif.related_resource_id
    ) {
      const tid = notif.metadata?.tmdb_id;
      if (tid) {
        const mtype = notif.metadata?.media_type === "tv" ? "tv" : "movie";
        const base = mtype === "tv" ? `/tv/${tid}` : `/movies/${tid}`;
        navigate(`${base}?review=${encodeURIComponent(notif.related_resource_id)}&comments=1`);
        return;
      }
    }
    const tid = notif.metadata?.tmdb_id;
    const mtype = notif.metadata?.media_type === "tv" ? "tv" : "movie";
    if (tid) {
      navigate(mtype === "tv" ? `/tv/${tid}` : `/movies/${tid}`);
      return;
    }
    if (notif.sender_id) {
      navigate(`/users/${notif.sender_id}`);
    }
  }

  return (
    <div className="stack-lg">
      <div className="page-header">
        <div>
          <h1>Notifications</h1>
          <p className="muted">
            {unreadCount > 0
              ? `You have ${unreadCount} unread notification${unreadCount === 1 ? "" : "s"}.`
              : "You are all caught up."}
          </p>
        </div>
        {unreadCount > 0 && (
          <button type="button" className="button button-secondary" onClick={handleMarkAllRead}>
            Mark All as Read
          </button>
        )}
      </div>

      {error && (
        <div className="alert alert-error section-error" role="alert">
          <span>{error}</span>
          <button type="button" className="button button-secondary" onClick={() => loadNotifications(1)}>
            Retry
          </button>
        </div>
      )}

      {loading && items.length === 0 ? (
        <div className="card">
          <p className="muted">Loading notifications...</p>
        </div>
      ) : items.length === 0 ? (
        <div className="card empty-state">
          <p className="muted">No notifications yet.</p>
        </div>
      ) : (
        <div className="stack-xs">
          {items.map((notif) => {
            const sender = notif.sender || {};
            const senderLabel =
              sender.username ? `@${sender.username}` : sender.display_name || "CineMate User";
            return (
              <div
                key={notif.id}
                className={`card notification-row ${notif.is_read ? "" : "notification-unread"}`}
              >
                <button
                  type="button"
                  className="notification-main-btn"
                  onClick={() => handleOpenNotification(notif)}
                >
                  {sender.profile_picture_url ? (
                    <img src={sender.profile_picture_url} alt={senderLabel} className="friend-avatar" />
                  ) : (
                    <div className="friend-avatar friend-avatar-fallback">
                      {senderLabel[0].toUpperCase()}
                    </div>
                  )}
                  <div className="stack-xs" style={{ textAlign: "left" }}>
                    <div>
                      <strong>{senderLabel}</strong> &middot; {notif.message}
                    </div>
                    <span className="muted" style={{ fontSize: "0.8rem" }}>
                      {formatRelativeTime(notif.created_at)}
                    </span>
                  </div>
                </button>
                {!notif.is_read && (
                  <button
                    type="button"
                    className="button button-secondary"
                    onClick={async () => {
                      const res = await markNotificationRead(notif.id);
                      setItems((prev) =>
                        prev.map((it) => (it.id === notif.id ? { ...it, is_read: true } : it))
                      );
                      const nextUnread = Number(res.unread_count ?? Math.max(0, unreadCount - 1));
                      setUnreadCount(nextUnread);
                      if (onUnreadCountChange) onUnreadCountChange(nextUnread);
                    }}
                  >
                    Mark Read
                  </button>
                )}
              </div>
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
            onClick={() => loadNotifications(page + 1)}
          >
            {loading ? "Loading..." : "Load More"}
          </button>
        </div>
      )}
    </div>
  );
}
