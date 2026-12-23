import { memo, useEffect, useMemo, useRef, useState } from "react";
import { fetchGiphyGifsByIds, fetchTrendingGiphyGifs, searchGiphyGifs } from "../../api/giphyApi";
import { getTmdbImageUrl, searchMulti } from "../../api/movieApi";
import { searchUsers } from "../../api/socialApi";
import CompactAttachment from "./CompactAttachment";
import MessageBubble from "./MessageBubble";

function getHeaderInfo(conv, currentUserId) {
  if (!conv) return { title: "Select a conversation", subtitle: "", online: false };
  if (conv.conversation_type === "channel") {
    return {
      title: `# ${conv.channel_slug || conv.name || conv.group_name || "general"}`,
      subtitle: conv.channel_description || conv.description || "Community channel",
      online: false,
    };
  }
  if (conv.conversation_type === "group") {
    const count = conv.participants?.length || conv.participant_ids?.length || 0;
    return { title: conv.group_name || "Group Conversation", subtitle: `${count} members`, online: false };
  }
  const other = (conv.participants || []).find((p) => String(p.id) !== String(currentUserId));
  const online = Boolean(other?.online);
  return {
    title: other?.display_name || other?.username || "Direct Message",
    subtitle: online ? "Online" : other?.username ? `@${other.username}` : "Offline",
    online,
  };
}

function ConversationView({
  conversation,
  currentUserId,
  messages = [],
  loadingMessages = false,
  loadingMore = false,
  hasMore = false,
  error = "",
  typingUsers = [],
  onBackMobile,
  onLoadOlder,
  onSendMessage,
  onRetryMessage,
  onEditMessage,
  onDeleteMessage,
  onToggleReaction,
  onTypingChange,
  onAddGroupMembers,
  onRemoveGroupMember,
  onUpdateGroup,
  onUpdateGroupMemberRole,
  onAcceptRequest,
  onDeclineRequest,
  onInvokeCineBot,
  onCreatePoll,
  onVotePoll,
  onStartNewMessage,
}) {
  const [text, setText] = useState("");
  const [pendingAttachments, setPendingAttachments] = useState([]);
  const [showAttachMenu, setShowAttachMenu] = useState(false);
  const [attachTab, setAttachTab] = useState("media"); // media | gif | link
  const [mediaQuery, setMediaQuery] = useState("");
  const [mediaResults, setMediaResults] = useState([]);
  const [searchingMedia, setSearchingMedia] = useState(false);
  const [gifQuery, setGifQuery] = useState("");
  const [gifResults, setGifResults] = useState([]);
  const [gifConfigured, setGifConfigured] = useState(true);
  const [gifStatusMsg, setGifStatusMsg] = useState("");
  const [searchingGifs, setSearchingGifs] = useState(false);
  const [linkUrl, setLinkUrl] = useState("");
  const [linkTitle, setLinkTitle] = useState("");

  const [showPollForm, setShowPollForm] = useState(false);
  const [pollQuestion, setPollQuestion] = useState("");
  const [pollOptions, setPollOptions] = useState(["", ""]);
  const [pollAllowChange, setPollAllowChange] = useState(false);
  const [pollCloseMinutes, setPollCloseMinutes] = useState("");
  const [creatingPoll, setCreatingPoll] = useState(false);
  const [replyTo, setReplyTo] = useState(null);
  const [editingMsg, setEditingMsg] = useState(null);
  const [showMembers, setShowMembers] = useState(false);
  const [editGroupName, setEditGroupName] = useState("");
  const [editGroupIcon, setEditGroupIcon] = useState("");
  const [editCinebotEnabled, setEditCinebotEnabled] = useState(true);
  const [savingGroup, setSavingGroup] = useState(false);
  const [memberQuery, setMemberQuery] = useState("");
  const [memberResults, setMemberResults] = useState([]);
  const [submitting, setSubmitting] = useState(false);
  const [composerError, setComposerError] = useState("");
  const [giphyMediaById, setGiphyMediaById] = useState({});
  const [resolvingGiphyIds, setResolvingGiphyIds] = useState({});

  const messagesEndRef = useRef(null);
  const typingTimerRef = useRef(null);
  const lastTypingSentRef = useRef(0);

  const messagesById = useMemo(() => {
    const map = new Map();
    for (const m of messages) {
      map.set(String(m.id), m);
    }
    return map;
  }, [messages]);

  useEffect(() => {
    setReplyTo(null);
    setEditingMsg(null);
    setPendingAttachments([]);
    setShowAttachMenu(false);
    setShowPollForm(false);
    setShowMembers(false);
    setComposerError("");
    setGiphyMediaById({});
    setResolvingGiphyIds({});
  }, [conversation?.id]);

  // Batch-resolve persisted GIPHY provider IDs for loaded messages (max 50 IDs/request, no caching)
  useEffect(() => {
    const neededIds = [];
    const seen = new Set();
    for (const msg of messages) {
      if (msg?.is_deleted || !Array.isArray(msg?.attachments)) continue;
      for (const att of msg.attachments) {
        if (
          att?.type === "gif" &&
          String(att.provider || "").toLowerCase() === "giphy" &&
          att.provider_id &&
          !att.url &&
          !att.preview_url &&
          !giphyMediaById[att.provider_id] &&
          !seen.has(att.provider_id)
        ) {
          seen.add(att.provider_id);
          neededIds.push(att.provider_id);
        }
      }
    }

    if (neededIds.length === 0) return undefined;

    const controller = new AbortController();
    setResolvingGiphyIds((prev) => {
      const next = { ...prev };
      for (const id of neededIds) next[id] = true;
      return next;
    });

    fetchGiphyGifsByIds(neededIds, { signal: controller.signal })
      .then((res) => {
        if (controller.signal.aborted) return;
        if (res?.itemsById && Object.keys(res.itemsById).length > 0) {
          setGiphyMediaById((prev) => ({ ...prev, ...res.itemsById }));
        }
      })
      .catch(() => {
        // Individual GIF failures must not break message rendering
      })
      .finally(() => {
        if (controller.signal.aborted) return;
        setResolvingGiphyIds((prev) => {
          const next = { ...prev };
          for (const id of neededIds) delete next[id];
          return next;
        });
      });

    return () => {
      controller.abort();
    };
  }, [messages, conversation?.id]);

  // Debounced Movie & TV search in composer
  useEffect(() => {
    const q = mediaQuery.trim();
    if (!showAttachMenu || attachTab !== "media" || !q) {
      setMediaResults([]);
      setSearchingMedia(false);
      return undefined;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setSearchingMedia(true);
      try {
        const res = await searchMulti({ query: q, page: 1 }, { signal: controller.signal });
        if (!controller.signal.aborted) {
          const items = (res?.data?.results || []).filter(
            (r) => (r.media_type === "movie" || r.media_type === "tv") && (r.title || r.name)
          );
          setMediaResults(items.slice(0, 8));
        }
      } catch {
        if (!controller.signal.aborted) setMediaResults([]);
      } finally {
        if (!controller.signal.aborted) setSearchingMedia(false);
      }
    }, 300);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [mediaQuery, showAttachMenu, attachTab]);

  // Direct client-side GIPHY search & trending in composer
  useEffect(() => {
    if (!showAttachMenu || attachTab !== "gif") {
      setGifResults([]);
      setSearchingGifs(false);
      return undefined;
    }
    const q = gifQuery.trim();
    const controller = new AbortController();
    const delayMs = q ? 300 : 0;
    const timer = window.setTimeout(async () => {
      setSearchingGifs(true);
      setGifStatusMsg("");
      try {
        const res = q
          ? await searchGiphyGifs({ query: q, limit: 12 }, { signal: controller.signal })
          : await fetchTrendingGiphyGifs({ limit: 12 }, { signal: controller.signal });
        if (!controller.signal.aborted) {
          setGifConfigured(res?.configured !== false);
          setGifResults(res?.items || []);
          if (res?.configured === false) {
            setGifStatusMsg(res?.message || "GIPHY search requires VITE_GIPHY_API_KEY.");
          }
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          setGifResults([]);
          setGifStatusMsg(err?.message || "GIPHY search failed.");
        }
      } finally {
        if (!controller.signal.aborted) setSearchingGifs(false);
      }
    }, delayMs);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [gifQuery, showAttachMenu, attachTab]);

  useEffect(() => {
    const prefersReduced =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
    messagesEndRef.current?.scrollIntoView?.({
      behavior: prefersReduced ? "auto" : "smooth",
      block: "end",
    });
  }, [messages.length, conversation?.id]);

  useEffect(() => {
    const q = memberQuery.trim();
    if (!showMembers || !q) {
      setMemberResults([]);
      return undefined;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const res = await searchUsers({ query: q, page: 1, limit: 8 }, { signal: controller.signal });
        if (!controller.signal.aborted) {
          const existing = new Set((conversation?.participant_ids || []).map(String));
          setMemberResults((res?.items || res?.users || []).filter((u) => !existing.has(String(u.id))));
        }
      } catch {
        // Ignore transient search failures
      }
    }, 250);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [memberQuery, showMembers, conversation?.participant_ids]);

  useEffect(() => {
    setEditGroupName(conversation?.group_name || "");
    setEditGroupIcon(conversation?.group_icon || "");
    setEditCinebotEnabled(conversation?.cinebot_enabled !== false);
  }, [conversation?.id, conversation?.group_name, conversation?.group_icon, conversation?.cinebot_enabled]);

  if (!conversation) {
    return (
      <section className="cm-chat-main cm-chat-empty-state" aria-label="Conversation view">
        <div className="cm-empty-card stack-sm">
          <h3>RAID Messages</h3>
          <p className="muted">
            Pick a conversation on the left, search any RAID user, or start a new direct message.
          </p>
          {onStartNewMessage && (
            <div>
              <button type="button" className="button" onClick={onStartNewMessage}>
                Start New Message
              </button>
            </div>
          )}
        </div>
      </section>
    );
  }

  const header = getHeaderInfo(conversation, currentUserId);
  const canModerate = ["owner", "admin", "moderator"].includes(conversation.my_role);
  const canCreatePoll =
    conversation.conversation_type === "group" || conversation.conversation_type === "channel";
  const canManageGroup =
    conversation.conversation_type === "group" && ["owner", "admin"].includes(conversation.my_role);
  const isGroupOwner =
    conversation.conversation_type === "group" &&
    (conversation.my_role === "owner" || String(conversation.creator_id) === String(currentUserId));
  const isDirectPending =
    conversation.conversation_type === "direct" && conversation.request_status === "pending";
  const isDirectDeclined =
    conversation.conversation_type === "direct" && conversation.request_status === "declined";
  const isDirectRecipient =
    conversation.conversation_type === "direct" &&
    String(conversation.recipient_id) === String(currentUserId);
  const canSendFirstPendingMessage =
    isDirectPending && !isDirectRecipient && messages.length === 0;
  const isComposerLocked = (isDirectPending && !canSendFirstPendingMessage) || isDirectDeclined;
  const isCinebotAvailable =
    (conversation.conversation_type === "group" || conversation.conversation_type === "channel") &&
    conversation.cinebot_enabled !== false;

  function handleInputChange(e) {
    const val = e.target.value;
    setText(val);
    const now = Date.now();
    if (val.trim() && now - lastTypingSentRef.current > 2500) {
      lastTypingSentRef.current = now;
      onTypingChange?.(true);
    }
    if (typingTimerRef.current) window.clearTimeout(typingTimerRef.current);
    typingTimerRef.current = window.setTimeout(() => {
      onTypingChange?.(false);
    }, 2200);
  }

  function handleSelectMediaItem(item) {
    const mType = item.media_type === "tv" ? "tv" : "movie";
    const rawDate = item.release_date || item.first_air_date || "";
    setPendingAttachments((prev) => [
      ...prev.slice(0, 4),
      {
        type: mType,
        tmdb_id: Number(item.id),
        media_type: mType,
        title: item.title || item.name,
        poster_path: item.poster_path || null,
        release_date: rawDate,
        release_year: rawDate ? String(rawDate).slice(0, 4) : "",
        detail_path: mType === "tv" ? `/tv/${item.id}` : `/movies/${item.id}`,
      },
    ]);
    setMediaQuery("");
    setMediaResults([]);
  }

  function handleSelectGif(gifItem) {
    // Persist only GIPHY provider ID & non-media metadata; never store GIPHY CDN URLs.
    setPendingAttachments((prev) => [
      ...prev.slice(0, 4),
      {
        type: "gif",
        provider: "giphy",
        provider_id: gifItem.provider_id,
        title: gifItem.title || "GIF",
        width: gifItem.width ?? null,
        height: gifItem.height ?? null,
      },
    ]);
    setGifQuery("");
    setGifResults([]);
    setShowAttachMenu(false);
  }

  async function handleCreatePollSubmit(e) {
    e.preventDefault();
    if (creatingPoll) return;
    const validOpts = pollOptions.map((o) => o.trim()).filter(Boolean);
    if (!pollQuestion.trim() || validOpts.length < 2) return;
    setCreatingPoll(true);
    setComposerError("");
    try {
      const mins = Number(pollCloseMinutes);
      const closesAt =
        Number.isFinite(mins) && mins > 0
          ? new Date(Date.now() + mins * 60 * 1000).toISOString()
          : null;
      await onCreatePoll?.({
        question: pollQuestion.trim(),
        options: validOpts,
        allowVoteChange: pollAllowChange,
        closesAt,
      });
      setPollQuestion("");
      setPollOptions(["", ""]);
      setPollAllowChange(false);
      setPollCloseMinutes("");
      setShowPollForm(false);
    } catch (err) {
      setComposerError(err?.message || "Failed to create poll.");
    } finally {
      setCreatingPoll(false);
    }
  }

  function handleAddLinkAttachment() {
    const raw = linkUrl.trim();
    if (!raw) return;
    setPendingAttachments((prev) => [
      ...prev.slice(0, 4),
      { type: "link", url: raw, title: linkTitle.trim() || raw },
    ]);
    setLinkUrl("");
    setLinkTitle("");
    setShowAttachMenu(false);
  }

  async function handleSubmit(e) {
    e.preventDefault();
    if (submitting) return;
    const trimmed = text.trim();
    if (!trimmed && pendingAttachments.length === 0) return;

    setComposerError("");
    setSubmitting(true);
    try {
      if (editingMsg) {
        await onEditMessage?.(editingMsg, trimmed);
        setEditingMsg(null);
      } else {
        await onSendMessage?.({
          content: trimmed,
          attachments: pendingAttachments,
          replyToId: replyTo?.id || null,
        });
        setReplyTo(null);
        setPendingAttachments([]);
        setShowAttachMenu(false);
      }
      setText("");
      onTypingChange?.(false);
    } catch (err) {
      setComposerError(err?.message || "Failed to send message.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="cm-chat-main" aria-label="Conversation view">
      <header className="cm-chat-header">
        <div className="cm-chat-header-left">
          {onBackMobile && (
            <button
              type="button"
              className="button button-secondary cm-btn-compact cm-mobile-back"
              onClick={onBackMobile}
              aria-label="Back to conversations"
            >
              ← Back
            </button>
          )}
          <div>
            <h2 className="cm-chat-header-title">{header.title}</h2>
            <span className={`cm-chat-header-sub ${header.online ? "is-online" : ""}`}>
              {header.subtitle}
            </span>
          </div>
        </div>

        {conversation.conversation_type === "group" && (
          <button
            type="button"
            className="button button-secondary cm-btn-compact"
            onClick={() => setShowMembers((v) => !v)}
          >
            {showMembers ? "Hide Group Info" : "Group Info"}
          </button>
        )}
      </header>

      {showMembers && conversation.conversation_type === "group" && (
        <div className="cm-group-members-panel stack-sm">
          {canManageGroup && (
            <form
              className="cm-attach-link-row"
              onSubmit={async (e) => {
                e.preventDefault();
                if (!editGroupName.trim() || savingGroup) return;
                setSavingGroup(true);
                try {
                  await onUpdateGroup?.({
                    group_name: editGroupName.trim(),
                    group_icon: editGroupIcon.trim(),
                    cinebot_enabled: editCinebotEnabled,
                  });
                } finally {
                  setSavingGroup(false);
                }
              }}
            >
              <input
                type="text"
                value={editGroupName}
                onChange={(e) => setEditGroupName(e.target.value)}
                placeholder="Group name"
                aria-label="Edit group name"
                maxLength={80}
              />
              <input
                type="url"
                value={editGroupIcon}
                onChange={(e) => setEditGroupIcon(e.target.value)}
                placeholder="Group image URL"
                aria-label="Edit group image URL"
                maxLength={300}
              />
              <label style={{ display: "inline-flex", alignItems: "center", gap: "0.3rem", fontSize: "0.78rem" }}>
                <input
                  type="checkbox"
                  checked={editCinebotEnabled}
                  onChange={(e) => setEditCinebotEnabled(e.target.checked)}
                />
                CineBot
              </label>
              <button type="submit" className="button cm-btn-compact" disabled={savingGroup}>
                {savingGroup ? "Saving..." : "Save"}
              </button>
            </form>
          )}

          <div className="cm-group-members-list">
            {(conversation.participants || []).map((p) => {
              const isCreator = String(p.id) === String(conversation.creator_id);
              const isSelf = String(p.id) === String(currentUserId);
              return (
                <div key={p.id} className="cm-group-member-row">
                  <span>
                    {p.display_name || p.username}
                    {isCreator ? " (Owner)" : ""}
                  </span>
                  <div className="row-actions">
                    {isGroupOwner && !isCreator && !isSelf && onUpdateGroupMemberRole && (
                      <button
                        type="button"
                        className="cm-msg-action-btn"
                        onClick={() => onUpdateGroupMemberRole(p.id, "admin")}
                        title="Promote to group admin"
                      >
                        Make Admin
                      </button>
                    )}
                    {(canManageGroup && !isSelf) || isSelf ? (
                      <button
                        type="button"
                        className="cm-msg-action-btn is-danger"
                        onClick={() => onRemoveGroupMember?.(p.id)}
                      >
                        {isSelf ? "Leave Group" : "Remove"}
                      </button>
                    ) : null}
                  </div>
                </div>
              );
            })}
          </div>

          {canManageGroup && (
            <div className="cm-group-add-row">
              <input
                type="search"
                value={memberQuery}
                onChange={(e) => setMemberQuery(e.target.value)}
                placeholder="Invite user by username..."
                aria-label="Add participant to group"
              />
              {memberResults.map((u) => (
                <button
                  key={u.id}
                  type="button"
                  className="button button-secondary cm-btn-compact"
                  onClick={() => {
                    setMemberQuery("");
                    onAddGroupMembers?.([u.id]);
                  }}
                >
                  + {u.display_name || u.username}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="cm-messages-scroll">
        {hasMore && (
          <div className="cm-load-older-wrap">
            <button
              type="button"
              className="button button-secondary cm-btn-compact"
              disabled={loadingMore}
              onClick={onLoadOlder}
            >
              {loadingMore ? "Loading..." : "Load older messages"}
            </button>
          </div>
        )}

        {error && (
          <div className="alert alert-error" role="alert">
            {error}
          </div>
        )}

        {loadingMessages && messages.length === 0 ? (
          <p className="muted" style={{ textAlign: "center", padding: "1.5rem" }}>
            Loading messages...
          </p>
        ) : messages.length === 0 ? (
          <p className="muted" style={{ textAlign: "center", padding: "1.5rem" }}>
            No messages yet. Say hello!
          </p>
        ) : (
          messages.map((msg) => (
            <MessageBubble
              key={msg.id}
              message={msg}
              currentUserId={currentUserId}
              participants={conversation.participants || []}
              replyTarget={msg.reply_to_id ? messagesById.get(String(msg.reply_to_id)) : null}
              canModerate={canModerate}
              giphyMediaById={giphyMediaById}
              resolvingGiphyIds={resolvingGiphyIds}
              onReply={(m) => {
                setEditingMsg(null);
                setReplyTo(m);
              }}
              onReact={onToggleReaction}
              onEdit={(m) => {
                setReplyTo(null);
                setEditingMsg(m);
                setText(m.content || "");
              }}
              onDelete={onDeleteMessage}
              onRetryOptimistic={onRetryMessage}
              onVotePoll={onVotePoll}
              onAnswerQuiz={(optionIndex) =>
                onInvokeCineBot?.({ command: "quiz_answer", optionIndex })
              }
              onConfirmSuggestedPoll={(suggestion) =>
                onCreatePoll?.({
                  question: suggestion.question,
                  options: suggestion.options,
                  allowVoteChange: false,
                  closesAt: null,
                })
              }
              onShareBotRecommendation={(rec) =>
                onSendMessage?.({
                  content: `CineBot recommended ${rec.title}!`,
                  attachments: [
                    {
                      type: rec.media_type === "tv" ? "tv" : "movie",
                      tmdb_id: Number(rec.tmdb_id),
                      media_type: rec.media_type === "tv" ? "tv" : "movie",
                      title: rec.title,
                      release_year: rec.year || "",
                      detail_path: rec.media_type === "tv" ? `/tv/${rec.tmdb_id}` : `/movies/${rec.tmdb_id}`,
                    },
                  ],
                })
              }
            />
          ))
        )}

        {typingUsers.length > 0 && (
          <div className="cm-typing-indicator" aria-live="polite">
            <span>{typingUsers.join(", ")} {typingUsers.length === 1 ? "is" : "are"} typing</span>
            <span className="cm-typing-dots" aria-hidden="true">
              <span />
              <span />
              <span />
            </span>
          </div>
        )}
        <div ref={messagesEndRef} aria-hidden="true" />
      </div>

      <footer className="cm-composer-wrap">
        {replyTo && (
          <div className="cm-composer-banner">
            <span>Replying to: {replyTo.content || "Attachment"}</span>
            <button type="button" className="cm-msg-action-btn" onClick={() => setReplyTo(null)}>
              Cancel
            </button>
          </div>
        )}

        {editingMsg && (
          <div className="cm-composer-banner">
            <span>Editing message</span>
            <button
              type="button"
              className="cm-msg-action-btn"
              onClick={() => {
                setEditingMsg(null);
                setText("");
              }}
            >
              Cancel
            </button>
          </div>
        )}

        {pendingAttachments.length > 0 && (
          <div className="cm-pending-attachments">
            {pendingAttachments.map((att, idx) => (
              <div key={idx} className="cm-pending-att-item">
                <CompactAttachment attachment={att} />
                <button
                  type="button"
                  className="cm-msg-action-btn is-danger"
                  onClick={() => setPendingAttachments((prev) => prev.filter((_, i) => i !== idx))}
                >
                  ×
                </button>
              </div>
            ))}
          </div>
        )}

        {showAttachMenu && (
          <div className="cm-attach-popover">
            <div className="cm-comm-tabs" style={{ padding: "0 0 0.45rem", borderBottom: "1px solid var(--cm-border)" }}>
              <button
                type="button"
                className={`cm-comm-tab ${attachTab === "media" ? "is-active" : ""}`}
                onClick={() => setAttachTab("media")}
              >
                Movies &amp; TV
              </button>
              <button
                type="button"
                className={`cm-comm-tab ${attachTab === "gif" ? "is-active" : ""}`}
                onClick={() => setAttachTab("gif")}
              >
                GIFs
              </button>
              <button
                type="button"
                className={`cm-comm-tab ${attachTab === "link" ? "is-active" : ""}`}
                onClick={() => setAttachTab("link")}
              >
                Link
              </button>
            </div>

            {attachTab === "media" && (
              <div className="stack-xs" style={{ marginTop: "0.45rem" }}>
                <input
                  type="search"
                  value={mediaQuery}
                  onChange={(e) => setMediaQuery(e.target.value)}
                  placeholder="Search movies or TV shows..."
                  aria-label="Search movies or TV shows to attach"
                />
                {searchingMedia && <span className="muted" style={{ fontSize: "0.76rem" }}>Searching...</span>}
                {mediaResults.length > 0 && (
                  <div className="cm-attach-results-list">
                    {mediaResults.map((item) => {
                      const poster = getTmdbImageUrl(item.poster_path, "w92");
                      const title = item.title || item.name;
                      const year = (item.release_date || item.first_air_date || "").slice(0, 4);
                      return (
                        <button
                          key={`${item.media_type}-${item.id}`}
                          type="button"
                          className="cm-attach-result-item"
                          onClick={() => handleSelectMediaItem(item)}
                        >
                          {poster && (
                            <img src={poster} alt={title} width="32" height="48" loading="lazy" />
                          )}
                          <div>
                            <strong>{title}</strong>
                            <span className="muted" style={{ fontSize: "0.74rem", display: "block" }}>
                              {year ? `${year} · ` : ""}
                              {item.media_type === "tv" ? "TV" : "Movie"}
                            </span>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            )}

            {attachTab === "gif" && (
              <div className="stack-xs" style={{ marginTop: "0.45rem" }}>
                <div className="cm-giphy-picker-header" style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "0.5rem" }}>
                  <input
                    type="search"
                    value={gifQuery}
                    onChange={(e) => setGifQuery(e.target.value)}
                    placeholder="Search GIPHY GIFs..."
                    aria-label="Search GIFs"
                    style={{ flex: 1 }}
                  />
                  <span
                    className="cm-giphy-attribution"
                    aria-label="Powered by GIPHY"
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      gap: "0.3rem",
                      fontSize: "0.7rem",
                      fontWeight: 700,
                      letterSpacing: "0.03em",
                      color: "#e2e8f0",
                      background: "linear-gradient(90deg, rgba(0,255,153,0.16), rgba(153,51,255,0.22))",
                      border: "1px solid rgba(255,255,255,0.14)",
                      borderRadius: "999px",
                      padding: "0.18rem 0.55rem",
                      whiteSpace: "nowrap",
                    }}
                  >
                    Powered by GIPHY
                  </span>
                </div>
                {searchingGifs && <span className="muted" style={{ fontSize: "0.76rem" }}>Searching GIPHY...</span>}
                {!gifConfigured && gifStatusMsg && (
                  <span className="muted" style={{ fontSize: "0.76rem" }}>{gifStatusMsg}</span>
                )}
                {gifConfigured && gifStatusMsg && (
                  <span className="cm-inline-error">{gifStatusMsg}</span>
                )}
                {gifResults.length > 0 && (
                  <div className="cm-gif-picker-grid">
                    {gifResults.map((g) => (
                      <button
                        key={g.provider_id}
                        type="button"
                        className="cm-gif-picker-btn"
                        onClick={() => handleSelectGif(g)}
                      >
                        <img src={g.preview_url || g.url} alt={g.title || "GIF"} loading="lazy" decoding="async" />
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            {attachTab === "link" && (
              <div className="cm-attach-link-row" style={{ marginTop: "0.45rem" }}>
                <input
                  type="url"
                  value={linkUrl}
                  onChange={(e) => setLinkUrl(e.target.value)}
                  placeholder="https://..."
                  aria-label="Attachment link URL"
                />
                <input
                  type="text"
                  value={linkTitle}
                  onChange={(e) => setLinkTitle(e.target.value)}
                  placeholder="Title (optional)"
                  aria-label="Attachment link title"
                />
                <button type="button" className="button button-secondary cm-btn-compact" onClick={handleAddLinkAttachment}>
                  Attach Link
                </button>
              </div>
            )}
          </div>
        )}

        {showPollForm && canCreatePoll && (
          <form className="cm-attach-popover stack-xs" onSubmit={handleCreatePollSubmit}>
            <strong style={{ fontSize: "0.84rem" }}>Create Poll</strong>
            <input
              type="text"
              value={pollQuestion}
              onChange={(e) => setPollQuestion(e.target.value)}
              placeholder="Ask a question..."
              aria-label="Poll question"
              maxLength={240}
            />
            {pollOptions.map((opt, idx) => (
              <input
                key={idx}
                type="text"
                value={opt}
                onChange={(e) =>
                  setPollOptions((prev) => prev.map((v, i) => (i === idx ? e.target.value : v)))
                }
                placeholder={`Option ${idx + 1}`}
                aria-label={`Poll option ${idx + 1}`}
                maxLength={80}
              />
            ))}
            <div className="cm-attach-link-row">
              {pollOptions.length < 6 && (
                <button
                  type="button"
                  className="button button-secondary cm-btn-compact"
                  onClick={() => setPollOptions((prev) => [...prev, ""])}
                >
                  + Option
                </button>
              )}
              <label style={{ display: "inline-flex", alignItems: "center", gap: "0.3rem", fontSize: "0.78rem" }}>
                <input
                  type="checkbox"
                  checked={pollAllowChange}
                  onChange={(e) => setPollAllowChange(e.target.checked)}
                />
                Allow vote change
              </label>
              <input
                type="number"
                min="1"
                max="10080"
                value={pollCloseMinutes}
                onChange={(e) => setPollCloseMinutes(e.target.value)}
                placeholder="Close mins (opt)"
                aria-label="Poll close minutes"
                style={{ width: 120 }}
              />
              <button type="submit" className="button cm-btn-compact" disabled={creatingPoll}>
                {creatingPoll ? "Posting..." : "Post Poll"}
              </button>
            </div>
          </form>
        )}

        {composerError && <span className="cm-inline-error">{composerError}</span>}

        {isDirectPending && (
          <div className="cm-request-banner" role="status">
            {isDirectRecipient ? (
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}>
                <span>Accept this message request to start chatting.</span>
                <div className="row-actions">
                  <button
                    type="button"
                    className="button cm-btn-compact"
                    onClick={() => onAcceptRequest?.(conversation.id)}
                  >
                    Accept
                  </button>
                  <button
                    type="button"
                    className="button button-secondary cm-btn-compact"
                    onClick={() => onDeclineRequest?.(conversation.id)}
                  >
                    Decline
                  </button>
                </div>
              </div>
            ) : canSendFirstPendingMessage ? (
              <span>
                First-contact message request: send your first message. Further messages unlock once accepted.
              </span>
            ) : (
              <span>
                Message request pending. You can send additional messages once accepted.
              </span>
            )}
          </div>
        )}

        {isDirectDeclined && (
          <div className="cm-request-banner" role="status">
            <span>This message request was declined.</span>
          </div>
        )}

        {isCinebotAvailable && !isComposerLocked && (
          <div className="cm-cinebot-bar" aria-label="CineBot quick commands">
            <span className="muted" style={{ fontSize: "0.74rem", fontWeight: 600 }}>CineBot:</span>
            {["/quiz", "/recommend", "/poll", "/summary", "/watchparty"].map((cmd) => (
              <button
                key={cmd}
                type="button"
                className="cm-msg-action-btn"
                onClick={() => onInvokeCineBot?.({ command: cmd.slice(1) })}
              >
                {cmd}
              </button>
            ))}
          </div>
        )}

        <form className="cm-composer-form" onSubmit={handleSubmit}>
          {!editingMsg && (
            <>
              <button
                type="button"
                className="button button-secondary cm-btn-compact"
                onClick={() => {
                  setShowPollForm(false);
                  setShowAttachMenu((v) => !v);
                }}
                aria-label="Attach content"
                title="Attach Movie, TV, GIF, or Link"
                disabled={isComposerLocked}
              >
                +
              </button>
              {canCreatePoll && (
                <button
                  type="button"
                  className="button button-secondary cm-btn-compact"
                  onClick={() => {
                    setShowAttachMenu(false);
                    setShowPollForm((v) => !v);
                  }}
                  aria-label="Create poll"
                  disabled={isComposerLocked}
                >
                  Poll
                </button>
              )}
            </>
          )}
          <input
            type="text"
            value={text}
            onChange={handleInputChange}
            placeholder={
              isComposerLocked
                ? "Messaging locked until request is accepted..."
                : editingMsg
                  ? "Edit your message..."
                  : "Message..."
            }
            aria-label="Message input"
            maxLength={2000}
            disabled={submitting || isComposerLocked}
          />
          <button
            type="submit"
            className="button cm-btn-compact"
            disabled={isComposerLocked || submitting || (!text.trim() && pendingAttachments.length === 0)}
          >
            {editingMsg ? "Save" : "Send"}
          </button>
        </form>
      </footer>
    </section>
  );
}

export default memo(ConversationView);
