import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  acceptMessageRequest,
  addGroupMembers,
  buildChatEventsUrl,
  createChatPoll,
  createGroupConversation,
  createOrGetDirectConversation,
  declineMessageRequest,
  deleteChatMessage,
  editChatMessage,
  fetchConversationMessages,
  fetchConversations,
  fetchMessageRequests,
  invokeCineBot,
  markConversationRead,
  removeGroupMember,
  sendChatMessage,
  sendTypingIndicator,
  toggleMessageReaction,
  updateGroupConversation,
  updateGroupMemberRole,
  voteChatPoll,
} from "../api/chatApi";
import {
  fetchCommunityDetails,
  fetchJoinedCommunities,
} from "../api/communityApi";
import CommunitiesHubSidebar from "../components/chat/CommunitiesHubSidebar";
import CommunityDiscoveryPanel from "../components/chat/CommunityDiscoveryPanel";
import CommunitySidebar from "../components/chat/CommunitySidebar";
import ConversationView from "../components/chat/ConversationView";
import DirectMessagesSidebar from "../components/chat/DirectMessagesSidebar";
import GroupsSidebar from "../components/chat/GroupsSidebar";
import NavigationRail from "../components/chat/NavigationRail";
import { useAuth } from "../context/AuthContext";
import { formatMessagePreview } from "../utils/chatPreview";

export default function MessagesPage() {
  const { user } = useAuth();
  const { conversationId: routeConversationId } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();

  const [railSection, setRailSection] = useState("dm"); // dm | groups | community
  const [focusSearchNonce, setFocusSearchNonce] = useState(0);
  const [communityPanelMode, setCommunityPanelMode] = useState("discover"); // discover | create
  const [conversations, setConversations] = useState([]);
  const [messageRequests, setMessageRequests] = useState({ incoming: [], outgoing: [] });
  const [joinedCommunities, setJoinedCommunities] = useState([]);
  const [activeCommunityId, setActiveCommunityId] = useState("");
  const [loadingConvs, setLoadingConvs] = useState(true);
  const [convsError, setConvsError] = useState("");
  const [activeId, setActiveId] = useState(routeConversationId || "");
  const [mobileShowChat, setMobileShowChat] = useState(Boolean(routeConversationId));

  const [messagesByConv, setMessagesByConv] = useState({});
  const [cursorByConv, setCursorByConv] = useState({});
  const [hasMoreByConv, setHasMoreByConv] = useState({});
  const [loadingMsgs, setLoadingMsgs] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [msgsError, setMsgsError] = useState("");
  const [typingByConv, setTypingByConv] = useState({});

  const lastEventIdRef = useRef(null);
  const activeIdRef = useRef(activeId);
  activeIdRef.current = activeId;

  const currentUserId = user?.id || "";

  useEffect(() => {
    if (routeConversationId) {
      setActiveId(routeConversationId);
      setMobileShowChat(true);
    }
  }, [routeConversationId]);

  const loadConversations = useCallback(async () => {
    setLoadingConvs(true);
    setConvsError("");
    try {
      const res = await fetchConversations({ page: 1, limit: 30 });
      const items = res?.items || [];
      setConversations(items);
      if (routeConversationId) {
        const matched = items.find((c) => String(c.id) === String(routeConversationId));
        if (matched?.conversation_type === "group") {
          setRailSection("groups");
        }
      } else if (!activeIdRef.current && items.length > 0) {
        setActiveId(items[0].id);
      }
    } catch (err) {
      setConvsError(err?.message || "Unable to load conversations.");
    } finally {
      setLoadingConvs(false);
    }
  }, [routeConversationId]);

  const loadJoinedCommunities = useCallback(async () => {
    try {
      const res = await fetchJoinedCommunities();
      const items = res?.items || [];
      setJoinedCommunities(items);
      return items;
    } catch {
      return [];
    }
  }, []);

  const loadMessageRequests = useCallback(async () => {
    try {
      const res = await fetchMessageRequests?.();
      if (res) {
        setMessageRequests({
          incoming: res.incoming || [],
          outgoing: res.outgoing || [],
        });
      }
    } catch {
      // Ignore transient request fetch errors
    }
  }, []);

  useEffect(() => {
    loadConversations();
    loadMessageRequests();
    loadJoinedCommunities();
  }, [loadConversations, loadMessageRequests, loadJoinedCommunities]);

  const activeCommunity = useMemo(
    () => joinedCommunities.find((c) => String(c.id) === String(activeCommunityId)) || null,
    [joinedCommunities, activeCommunityId]
  );

  const activeConversation = useMemo(() => {
    const dmMatch = conversations.find((c) => String(c.id) === String(activeId));
    if (dmMatch) return dmMatch;
    for (const comm of joinedCommunities) {
      const chMatch = (comm.channels || []).find((ch) => String(ch.id) === String(activeId));
      if (chMatch) {
        return {
          ...chMatch,
          conversation_type: "channel",
          my_role: comm.my_role,
          channel_description: chMatch.description,
        };
      }
    }
    return null;
  }, [conversations, joinedCommunities, activeId]);

  // Load initial messages for active conversation
  useEffect(() => {
    if (!activeId) return undefined;
    const controller = new AbortController();
    setMsgsError("");
    setLoadingMsgs(true);

    fetchConversationMessages(activeId, { limit: 30 }, { signal: controller.signal })
      .then((res) => {
        if (controller.signal.aborted) return;
        const items = res?.items || [];
        setMessagesByConv((prev) => ({ ...prev, [activeId]: items }));
        setCursorByConv((prev) => ({ ...prev, [activeId]: res?.next_cursor || null }));
        setHasMoreByConv((prev) => ({ ...prev, [activeId]: Boolean(res?.has_more) }));

        const lastMsg = items[items.length - 1];
        markConversationRead(activeId, lastMsg?.id || null).catch(() => {});
        setConversations((prev) =>
          prev.map((c) => (String(c.id) === String(activeId) ? { ...c, unread_count: 0 } : c))
        );
      })
      .catch((err) => {
        if (!controller.signal.aborted && err?.code !== "REQUEST_ABORTED") {
          setMsgsError(err?.message || "Failed to load messages.");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingMsgs(false);
      });

    return () => controller.abort();
  }, [activeId]);

  // SSE realtime subscription with Last-Event-ID / since_id reconnect & deduplication
  useEffect(() => {
    if (!currentUserId || typeof window === "undefined" || typeof window.EventSource === "undefined") {
      return undefined;
    }

    let es = null;
    let closed = false;
    let reconnectTimer = null;
    let retryMs = 1500;
    const typingTimers = new Map();

    function handleIncomingEvent(rawType, rawData, eventId) {
      if (eventId && eventId !== "0") {
        lastEventIdRef.current = eventId;
      }
      let parsed;
      try {
        parsed = JSON.parse(rawData);
      } catch {
        return;
      }
      if (parsed?.id && !lastEventIdRef.current) {
        lastEventIdRef.current = parsed.id;
      }
      const convId = String(parsed?.conversation_id || "");
      const payload = parsed?.payload || {};
      if (!convId) return;

      if (rawType === "message.created" && payload.message) {
        const msg = payload.message;
        setMessagesByConv((prev) => {
          const existing = prev[convId] || [];
          if (existing.some((m) => String(m.id) === String(msg.id))) return prev;
          return { ...prev, [convId]: [...existing, msg] };
        });
        setConversations((prev) =>
          prev.map((c) => {
            if (String(c.id) !== convId) return c;
            const isViewing = String(activeIdRef.current) === convId;
            const isOwn = String(msg.sender_id) === String(currentUserId);
            return {
              ...c,
              last_message: {
                message_id: msg.id,
                sender_id: msg.sender_id,
                preview: formatMessagePreview(msg),
                message_type: msg.message_type,
                created_at: msg.created_at,
              },
              last_message_at: msg.created_at,
              unread_count: isViewing || isOwn ? 0 : Number(c.unread_count || 0) + 1,
            };
          })
        );
        if (String(activeIdRef.current) === convId && String(msg.sender_id) !== String(currentUserId)) {
          markConversationRead(convId, msg.id).catch(() => {});
        }
      } else if (rawType === "message.updated" && payload.message) {
        const msg = payload.message;
        setMessagesByConv((prev) => ({
          ...prev,
          [convId]: (prev[convId] || []).map((m) => (String(m.id) === String(msg.id) ? msg : m)),
        }));
      } else if (rawType === "message.deleted" && payload.message_id) {
        const delId = String(payload.message_id);
        setMessagesByConv((prev) => ({
          ...prev,
          [convId]: (prev[convId] || []).map((m) =>
            String(m.id) === delId ? { ...m, is_deleted: true, content: "", attachments: [], reactions: {} } : m
          ),
        }));
      } else if (rawType === "message.reaction" && payload.message_id) {
        const targetId = String(payload.message_id);
        setMessagesByConv((prev) => ({
          ...prev,
          [convId]: (prev[convId] || []).map((m) =>
            String(m.id) === targetId ? { ...m, reactions: payload.reactions || {} } : m
          ),
        }));
      } else if (rawType === "poll.updated" && payload.poll) {
        const updatedPoll = payload.poll;
        setMessagesByConv((prev) => ({
          ...prev,
          [convId]: (prev[convId] || []).map((m) =>
            m.poll && String(m.poll.id) === String(updatedPoll.id)
              ? { ...m, poll: { ...updatedPoll, my_vote_option_id: m.poll.my_vote_option_id } }
              : m
          ),
        }));
      } else if (rawType === "conversation.request_updated" && payload.conversation) {
        const updatedConv = payload.conversation;
        setConversations((prev) => {
          const exists = prev.some((c) => String(c.id) === String(updatedConv.id));
          return exists
            ? prev.map((c) => (String(c.id) === String(updatedConv.id) ? updatedConv : c))
            : [updatedConv, ...prev];
        });
        loadMessageRequests();
      } else if (rawType === "conversation.updated" && payload.conversation) {
        const updatedConv = payload.conversation;
        setConversations((prev) =>
          prev.map((c) => (String(c.id) === String(updatedConv.id) ? updatedConv : c))
        );
      } else if (rawType === "typing.start" || rawType === "typing.stop") {
        const actorId = String(payload.user_id || "");
        if (!actorId || actorId === String(currentUserId)) return;
        const timerKey = `${convId}:${actorId}`;
        if (typingTimers.has(timerKey)) {
          window.clearTimeout(typingTimers.get(timerKey));
          typingTimers.delete(timerKey);
        }
        setTypingByConv((prev) => {
          const current = prev[convId] || [];
          const next =
            rawType === "typing.start"
              ? Array.from(new Set([...current, actorId]))
              : current.filter((id) => id !== actorId);
          return { ...prev, [convId]: next };
        });
        if (rawType === "typing.start") {
          const t = window.setTimeout(() => {
            setTypingByConv((prev) => ({
              ...prev,
              [convId]: (prev[convId] || []).filter((id) => id !== actorId),
            }));
          }, 4000);
          typingTimers.set(timerKey, t);
        }
      }
    }

    function connect() {
      if (closed) return;
      const url = buildChatEventsUrl({ sinceId: lastEventIdRef.current });
      es = new window.EventSource(url, { withCredentials: true });
      es.onopen = () => {
        retryMs = 1500;
      };
      for (const evName of [
        "message.created",
        "message.updated",
        "message.deleted",
        "message.reaction",
        "poll.updated",
        "conversation.request_updated",
        "conversation.updated",
        "typing.start",
        "typing.stop",
      ]) {
        es.addEventListener(evName, (ev) => handleIncomingEvent(evName, ev.data, ev.lastEventId));
      }
      es.onerror = () => {
        es?.close();
        if (!closed) {
          reconnectTimer = window.setTimeout(() => {
            retryMs = Math.min(10000, retryMs * 2);
            connect();
          }, retryMs);
        }
      };
    }

    connect();

    return () => {
      closed = true;
      es?.close();
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      for (const t of typingTimers.values()) window.clearTimeout(t);
      typingTimers.clear();
    };
  }, [currentUserId]);

  const handleSelectConversation = useCallback(
    (convId) => {
      setActiveId(convId);
      setMobileShowChat(true);
      navigate(`/messages/${convId}`, { replace: true });
    },
    [navigate]
  );

  const handleStartDirect = useCallback(
    async (targetUserId) => {
      const res = await createOrGetDirectConversation(targetUserId);
      const conv = res?.conversation;
      if (!conv) return;
      setConversations((prev) => {
        const exists = prev.some((c) => String(c.id) === String(conv.id));
        return exists ? prev.map((c) => (String(c.id) === String(conv.id) ? conv : c)) : [conv, ...prev];
      });
      loadMessageRequests();
      handleSelectConversation(conv.id);
    },
    [handleSelectConversation, loadMessageRequests]
  );

  useEffect(() => {
    const targetUserId = searchParams.get("to");
    if (!targetUserId || !currentUserId) return;
    setRailSection("dm");
    const nextParams = new URLSearchParams(searchParams);
    nextParams.delete("to");
    setSearchParams(nextParams, { replace: true });
    handleStartDirect(targetUserId).catch((err) => {
      setConvsError(err?.message || "Unable to open direct message.");
    });
  }, [searchParams, setSearchParams, currentUserId, handleStartDirect]);

  const handleCreateGroup = useCallback(
    async ({ groupName, groupIcon = null, participantIds }) => {
      const res = await createGroupConversation({ groupName, groupIcon, participantIds });
      const conv = res?.conversation;
      if (!conv) return;
      setConversations((prev) => [conv, ...prev]);
      setRailSection("groups");
      handleSelectConversation(conv.id);
    },
    [handleSelectConversation]
  );

  const handleAcceptRequest = useCallback(
    async (convId) => {
      const res = await acceptMessageRequest(convId);
      const conv = res?.conversation;
      if (conv) {
        setConversations((prev) => {
          const exists = prev.some((c) => String(c.id) === String(conv.id));
          return exists ? prev.map((c) => (String(c.id) === String(conv.id) ? conv : c)) : [conv, ...prev];
        });
      }
      loadMessageRequests();
    },
    [loadMessageRequests]
  );

  const handleDeclineRequest = useCallback(
    async (convId) => {
      const res = await declineMessageRequest(convId);
      const conv = res?.conversation;
      if (conv) {
        setConversations((prev) =>
          prev.map((c) => (String(c.id) === String(conv.id) ? conv : c))
        );
      }
      loadMessageRequests();
    },
    [loadMessageRequests]
  );

  const handleLoadOlder = useCallback(async () => {
    const cursor = cursorByConv[activeId];
    if (!activeId || !cursor || loadingMore) return;
    setLoadingMore(true);
    try {
      const res = await fetchConversationMessages(activeId, { limit: 30, beforeId: cursor });
      const older = res?.items || [];
      setMessagesByConv((prev) => {
        const current = prev[activeId] || [];
        const existingIds = new Set(current.map((m) => String(m.id)));
        const merged = [...older.filter((m) => !existingIds.has(String(m.id))), ...current];
        return { ...prev, [activeId]: merged };
      });
      setCursorByConv((prev) => ({ ...prev, [activeId]: res?.next_cursor || null }));
      setHasMoreByConv((prev) => ({ ...prev, [activeId]: Boolean(res?.has_more) }));
    } finally {
      setLoadingMore(false);
    }
  }, [activeId, cursorByConv, loadingMore]);

  const handleSendMessage = useCallback(
    async ({ content, attachments, replyToId }) => {
      if (!activeId) return;
      const tempId = `opt-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      const optimisticMsg = {
        id: tempId,
        conversation_id: activeId,
        sender_id: currentUserId,
        sender: { id: currentUserId, username: user?.username, display_name: user?.display_name },
        content,
        attachments: attachments || [],
        reply_to_id: replyToId || null,
        reactions: {},
        created_at: new Date().toISOString(),
        _optimistic: true,
      };
      setMessagesByConv((prev) => ({
        ...prev,
        [activeId]: [...(prev[activeId] || []), optimisticMsg],
      }));

      try {
        const res = await sendChatMessage(activeId, { content, attachments, replyToId });
        const saved = res?.message;
        if (saved) {
          setMessagesByConv((prev) => {
            const list = prev[activeId] || [];
            const withoutTemp = list.filter((m) => m.id !== tempId);
            if (withoutTemp.some((m) => String(m.id) === String(saved.id))) {
              return { ...prev, [activeId]: withoutTemp };
            }
            return { ...prev, [activeId]: [...withoutTemp, saved] };
          });
          setConversations((prev) =>
            prev.map((c) =>
              String(c.id) === String(activeId)
                ? {
                    ...c,
                    last_message: {
                      message_id: saved.id,
                      sender_id: saved.sender_id,
                      preview: formatMessagePreview(saved),
                      message_type: saved.message_type,
                      created_at: saved.created_at,
                    },
                    last_message_at: saved.created_at,
                  }
                : c
            )
          );
        }
      } catch (err) {
        setMessagesByConv((prev) => ({
          ...prev,
          [activeId]: (prev[activeId] || []).map((m) =>
            m.id === tempId ? { ...m, _optimistic: false, _failed: true } : m
          ),
        }));
        throw err;
      }
    },
    [activeId, currentUserId, user?.display_name, user?.username]
  );

  const handleRetryOptimistic = useCallback(
    async (failedMsg) => {
      if (!activeId) return;
      setMessagesByConv((prev) => ({
        ...prev,
        [activeId]: (prev[activeId] || []).filter((m) => m.id !== failedMsg.id),
      }));
      await handleSendMessage({
        content: failedMsg.content || "",
        attachments: failedMsg.attachments || [],
        replyToId: failedMsg.reply_to_id || null,
      });
    },
    [activeId, handleSendMessage]
  );

  const handleEditMessage = useCallback(
    async (msg, newContent) => {
      if (!activeId) return;
      const res = await editChatMessage(activeId, msg.id, newContent);
      const updated = res?.message;
      if (updated) {
        setMessagesByConv((prev) => ({
          ...prev,
          [activeId]: (prev[activeId] || []).map((m) => (String(m.id) === String(updated.id) ? updated : m)),
        }));
      }
    },
    [activeId]
  );

  const handleDeleteMessage = useCallback(
    async (msg) => {
      if (!activeId) return;
      const res = await deleteChatMessage(activeId, msg.id);
      const updated = res?.message;
      if (updated) {
        setMessagesByConv((prev) => ({
          ...prev,
          [activeId]: (prev[activeId] || []).map((m) => (String(m.id) === String(updated.id) ? updated : m)),
        }));
      }
    },
    [activeId]
  );

  const handleToggleReaction = useCallback(
    async (msg, emoji) => {
      if (!activeId) return;
      const res = await toggleMessageReaction(activeId, msg.id, emoji);
      const updated = res?.message;
      if (updated) {
        setMessagesByConv((prev) => ({
          ...prev,
          [activeId]: (prev[activeId] || []).map((m) => (String(m.id) === String(updated.id) ? updated : m)),
        }));
      }
    },
    [activeId]
  );

  const handleCreatePoll = useCallback(
    async ({ question, options, allowVoteChange, closesAt }) => {
      if (!activeId) return;
      const res = await createChatPoll(activeId, { question, options, allowVoteChange, closesAt });
      const msg = res?.message;
      if (msg) {
        setMessagesByConv((prev) => {
          const list = prev[activeId] || [];
          if (list.some((m) => String(m.id) === String(msg.id))) return prev;
          return { ...prev, [activeId]: [...list, msg] };
        });
      }
    },
    [activeId]
  );

  const handleVotePoll = useCallback(
    async (pollId, optionId) => {
      if (!activeId) return;
      const res = await voteChatPoll(activeId, pollId, optionId);
      const updatedPoll = res?.poll;
      if (updatedPoll) {
        setMessagesByConv((prev) => ({
          ...prev,
          [activeId]: (prev[activeId] || []).map((m) =>
            m.poll && String(m.poll.id) === String(updatedPoll.id) ? { ...m, poll: updatedPoll } : m
          ),
        }));
      }
    },
    [activeId]
  );

  const handleAddGroupMembers = useCallback(
    async (participantIds) => {
      if (!activeId) return;
      const res = await addGroupMembers(activeId, participantIds);
      if (res?.conversation) {
        setConversations((prev) =>
          prev.map((c) => (String(c.id) === String(activeId) ? res.conversation : c))
        );
      }
    },
    [activeId]
  );

  const handleRemoveGroupMember = useCallback(
    async (targetUserId) => {
      if (!activeId) return;
      await removeGroupMember(activeId, targetUserId);
      if (String(targetUserId) === String(currentUserId)) {
        setConversations((prev) => prev.filter((c) => String(c.id) !== String(activeId)));
        setActiveId("");
        setMobileShowChat(false);
        navigate("/messages", { replace: true });
      } else {
        loadConversations();
      }
    },
    [activeId, currentUserId, loadConversations, navigate]
  );

  const handleUpdateGroup = useCallback(
    async (updates) => {
      if (!activeId) return;
      const res = await updateGroupConversation(activeId, updates);
      if (res?.conversation) {
        setConversations((prev) =>
          prev.map((c) => (String(c.id) === String(activeId) ? res.conversation : c))
        );
      }
    },
    [activeId]
  );

  const handleUpdateGroupMemberRole = useCallback(
    async (targetUserId, role) => {
      if (!activeId) return;
      await updateGroupMemberRole(activeId, targetUserId, role);
      loadConversations();
    },
    [activeId, loadConversations]
  );

  const handleInvokeCineBot = useCallback(
    async ({ command, arg = "", optionIndex = null }) => {
      if (!activeId) return;
      const res = await invokeCineBot(activeId, { command, arg, optionIndex });
      const botMsg = res?.message;
      if (botMsg) {
        setMessagesByConv((prev) => {
          const list = prev[activeId] || [];
          if (list.some((m) => String(m.id) === String(botMsg.id))) return prev;
          return { ...prev, [activeId]: [...list, botMsg] };
        });
      }
    },
    [activeId]
  );

  const dmUnread = useMemo(
    () =>
      conversations
        .filter((c) => c.conversation_type === "direct")
        .reduce((sum, c) => sum + Number(c.unread_count || 0), 0),
    [conversations]
  );
  const groupUnread = useMemo(
    () =>
      conversations
        .filter((c) => c.conversation_type === "group")
        .reduce((sum, c) => sum + Number(c.unread_count || 0), 0),
    [conversations]
  );

  const typingNames = useMemo(() => {
    const ids = typingByConv[activeId] || [];
    if (!ids.length || !activeConversation) return [];
    const byId = new Map((activeConversation.participants || []).map((p) => [String(p.id), p]));
    return ids.map((id) => byId.get(id)?.display_name || byId.get(id)?.username || "Someone");
  }, [typingByConv, activeId, activeConversation]);

  return (
    <div className={`cm-chat-shell ${mobileShowChat ? "is-mobile-chat" : "is-mobile-list"}`}>
      <NavigationRail
        activeSection={railSection}
        dmUnread={dmUnread}
        groupUnread={groupUnread}
        pendingRequestsCount={(messageRequests?.incoming || []).length}
        onSelectSection={(sec) => {
          setRailSection(sec);
          setMobileShowChat(false);
          if (sec === "dm") {
            const firstDm = conversations.find(
              (c) =>
                c.conversation_type === "direct" &&
                (!c.request_status || c.request_status === "accepted")
            );
            if (firstDm) setActiveId(firstDm.id);
          } else if (sec === "groups") {
            const firstGrp = conversations.find((c) => c.conversation_type === "group");
            if (firstGrp) setActiveId(firstGrp.id);
          } else if (sec === "community") {
            if (!activeCommunityId && joinedCommunities.length > 0) {
              const first = joinedCommunities[0];
              setActiveCommunityId(first.id);
              if (first.channels?.[0]) setActiveId(first.channels[0].id);
            }
          }
        }}
      />

      {railSection === "dm" ? (
        <DirectMessagesSidebar
          currentUserId={currentUserId}
          conversations={conversations}
          messageRequests={messageRequests}
          activeConversationId={activeId}
          loading={loadingConvs}
          error={convsError}
          onSelectConversation={handleSelectConversation}
          onStartDirectConversation={handleStartDirect}
          onAcceptRequest={handleAcceptRequest}
          onDeclineRequest={handleDeclineRequest}
          onRetryLoad={loadConversations}
          focusSearchNonce={focusSearchNonce}
        />
      ) : railSection === "groups" ? (
        <GroupsSidebar
          currentUserId={currentUserId}
          conversations={conversations}
          activeConversationId={activeId}
          loading={loadingConvs}
          error={convsError}
          onSelectConversation={handleSelectConversation}
          onCreateGroupConversation={handleCreateGroup}
          onRetryLoad={loadConversations}
        />
      ) : railSection === "community" && activeCommunity ? (
        <CommunitySidebar
          community={activeCommunity}
          currentUserId={currentUserId}
          activeChannelId={activeId}
          onBackToCommunities={() => {
            setActiveCommunityId("");
            setMobileShowChat(false);
          }}
          onSelectChannel={(ch) => {
            setActiveId(ch.id);
            setMobileShowChat(true);
            navigate(`/messages/${ch.id}`, { replace: true });
          }}
          onCommunityUpdated={async (commId, preferredChannelId = null) => {
            const updatedList = await loadJoinedCommunities();
            try {
              const det = await fetchCommunityDetails(commId);
              if (det?.community) {
                setJoinedCommunities((prev) =>
                  prev.map((c) => (String(c.id) === String(commId) ? det.community : c))
                );
                if (preferredChannelId) {
                  setActiveId(preferredChannelId);
                } else if (!det.community.channels?.some((c) => String(c.id) === String(activeId))) {
                  if (det.community.channels?.[0]) setActiveId(det.community.channels[0].id);
                }
              }
            } catch {
              if (!updatedList.length) setActiveCommunityId("");
            }
          }}
          onCommunityLeftOrDeleted={async () => {
            const remaining = await loadJoinedCommunities();
            if (remaining.length > 0) {
              setActiveCommunityId(remaining[0].id);
              setActiveId(remaining[0].channels?.[0]?.id || "");
            } else {
              setActiveCommunityId("");
              setActiveId("");
            }
          }}
        />
      ) : (
        <CommunitiesHubSidebar
          joinedCommunities={joinedCommunities}
          activeCommunityId={activeCommunityId}
          communityTab={communityPanelMode}
          onSelectCommunityTab={(tab) => {
            setCommunityPanelMode(tab);
            setActiveCommunityId("");
            setMobileShowChat(true);
          }}
          onSelectCommunity={(commId) => {
            setActiveCommunityId(commId);
            const comm = joinedCommunities.find((c) => String(c.id) === String(commId));
            if (comm?.channels?.[0]) {
              setActiveId(comm.channels[0].id);
              setMobileShowChat(true);
            }
          }}
        />
      )}

      {railSection === "community" && !activeCommunity ? (
        <CommunityDiscoveryPanel
          mode={communityPanelMode}
          onBack={() => setMobileShowChat(false)}
          onCommunityJoinedOrCreated={async (comm) => {
            await loadJoinedCommunities();
            setActiveCommunityId(comm.id);
            setRailSection("community");
            if (comm.channels?.[0]) {
              setActiveId(comm.channels[0].id);
            } else {
              try {
                const det = await fetchCommunityDetails(comm.id);
                if (det?.community) {
                  setJoinedCommunities((prev) =>
                    prev.map((c) => (String(c.id) === String(comm.id) ? det.community : c))
                  );
                  if (det.community.channels?.[0]) setActiveId(det.community.channels[0].id);
                }
              } catch {
                // Ignore
              }
            }
          }}
        />
      ) : (
        <ConversationView
          conversation={activeConversation}
          currentUserId={currentUserId}
          messages={messagesByConv[activeId] || []}
          loadingMessages={loadingMsgs}
          loadingMore={loadingMore}
          hasMore={Boolean(hasMoreByConv[activeId])}
          error={msgsError}
          typingUsers={typingNames}
          onBackMobile={() => setMobileShowChat(false)}
          onLoadOlder={handleLoadOlder}
          onSendMessage={handleSendMessage}
          onRetryMessage={handleRetryOptimistic}
          onEditMessage={handleEditMessage}
          onDeleteMessage={handleDeleteMessage}
          onToggleReaction={handleToggleReaction}
          onTypingChange={(isTyping) => {
            if (activeId) sendTypingIndicator(activeId, isTyping).catch(() => {});
          }}
          onAddGroupMembers={handleAddGroupMembers}
          onRemoveGroupMember={handleRemoveGroupMember}
          onUpdateGroup={handleUpdateGroup}
          onUpdateGroupMemberRole={handleUpdateGroupMemberRole}
          onAcceptRequest={handleAcceptRequest}
          onDeclineRequest={handleDeclineRequest}
          onInvokeCineBot={handleInvokeCineBot}
          onCreatePoll={handleCreatePoll}
          onVotePoll={handleVotePoll}
          onStartNewMessage={() => {
            setRailSection("dm");
            setMobileShowChat(false);
            setFocusSearchNonce((n) => n + 1);
          }}
        />
      )}
    </div>
  );
}
