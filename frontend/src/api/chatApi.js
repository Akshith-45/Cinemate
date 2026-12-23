import { API_BASE_URL, apiRequest } from "./client";

const unwrap = (res) => res?.data ?? res;

export function fetchConversations({ page = 1, limit = 25 } = {}, options = {}) {
  const params = new URLSearchParams({ page: String(page), limit: String(limit) });
  return apiRequest(`/chat/conversations?${params.toString()}`, { signal: options.signal }).then(unwrap);
}

export function createOrGetDirectConversation(targetUserId) {
  return apiRequest("/chat/conversations/direct", {
    method: "POST",
    body: { target_user_id: targetUserId },
  }).then(unwrap);
}

export function fetchMessageRequests(options = {}) {
  return apiRequest("/chat/requests", { signal: options.signal }).then(unwrap);
}

export function acceptMessageRequest(conversationId) {
  return apiRequest(`/chat/conversations/${encodeURIComponent(conversationId)}/request/accept`, {
    method: "POST",
  }).then(unwrap);
}

export function declineMessageRequest(conversationId) {
  return apiRequest(`/chat/conversations/${encodeURIComponent(conversationId)}/request/decline`, {
    method: "POST",
  }).then(unwrap);
}

export function updateGroupConversation(conversationId, updates) {
  return apiRequest(`/chat/conversations/${encodeURIComponent(conversationId)}`, {
    method: "PATCH",
    body: updates,
  }).then(unwrap);
}

export function updateGroupMemberRole(conversationId, targetUserId, role) {
  return apiRequest(
    `/chat/conversations/${encodeURIComponent(conversationId)}/members/${encodeURIComponent(targetUserId)}`,
    {
      method: "PATCH",
      body: { role },
    }
  ).then(unwrap);
}

export function invokeCineBot(conversationId, { command, arg = "", optionIndex = null }) {
  return apiRequest(`/chat/conversations/${encodeURIComponent(conversationId)}/cinebot`, {
    method: "POST",
    body: {
      command,
      ...(arg ? { arg } : {}),
      ...(optionIndex !== null && optionIndex !== undefined ? { option_index: optionIndex } : {}),
    },
  }).then(unwrap);
}

export function createGroupConversation({ groupName, participantIds, groupIcon = null }) {
  return apiRequest("/chat/conversations/group", {
    method: "POST",
    body: {
      group_name: groupName,
      participant_ids: participantIds,
      ...(groupIcon ? { group_icon: groupIcon } : {}),
    },
  }).then(unwrap);
}

export function fetchConversationDetails(conversationId, options = {}) {
  return apiRequest(`/chat/conversations/${encodeURIComponent(conversationId)}`, {
    signal: options.signal,
  }).then(unwrap);
}

export function addGroupMembers(conversationId, participantIds) {
  return apiRequest(`/chat/conversations/${encodeURIComponent(conversationId)}/members`, {
    method: "POST",
    body: { participant_ids: participantIds },
  }).then(unwrap);
}

export function removeGroupMember(conversationId, targetUserId) {
  return apiRequest(
    `/chat/conversations/${encodeURIComponent(conversationId)}/members/${encodeURIComponent(targetUserId)}`,
    { method: "DELETE" }
  ).then(unwrap);
}

export function fetchConversationMessages(
  conversationId,
  { limit = 30, beforeId = null } = {},
  options = {}
) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (beforeId) params.set("before_id", beforeId);
  return apiRequest(
    `/chat/conversations/${encodeURIComponent(conversationId)}/messages?${params.toString()}`,
    { signal: options.signal }
  ).then(unwrap);
}

export function sendChatMessage(conversationId, { content = "", attachments = [], replyToId = null }) {
  return apiRequest(`/chat/conversations/${encodeURIComponent(conversationId)}/messages`, {
    method: "POST",
    body: {
      content,
      attachments,
      ...(replyToId ? { reply_to_id: replyToId } : {}),
    },
  }).then(unwrap);
}

export function editChatMessage(conversationId, messageId, content) {
  return apiRequest(
    `/chat/conversations/${encodeURIComponent(conversationId)}/messages/${encodeURIComponent(messageId)}`,
    {
      method: "PATCH",
      body: { content },
    }
  ).then(unwrap);
}

export function deleteChatMessage(conversationId, messageId) {
  return apiRequest(
    `/chat/conversations/${encodeURIComponent(conversationId)}/messages/${encodeURIComponent(messageId)}`,
    { method: "DELETE" }
  ).then(unwrap);
}

export function toggleMessageReaction(conversationId, messageId, emoji) {
  return apiRequest(
    `/chat/conversations/${encodeURIComponent(conversationId)}/messages/${encodeURIComponent(messageId)}/reactions`,
    {
      method: "POST",
      body: { emoji },
    }
  ).then(unwrap);
}

export function markConversationRead(conversationId, messageId = null) {
  return apiRequest(`/chat/conversations/${encodeURIComponent(conversationId)}/read`, {
    method: "POST",
    body: messageId ? { message_id: messageId } : {},
  }).then(unwrap);
}

export function sendTypingIndicator(conversationId, isTyping = true) {
  return apiRequest(`/chat/conversations/${encodeURIComponent(conversationId)}/typing`, {
    method: "POST",
    body: { is_typing: Boolean(isTyping) },
  }).then(unwrap);
}

export function createChatPoll(
  conversationId,
  { question, options, allowVoteChange = false, closesAt = null }
) {
  return apiRequest(`/chat/conversations/${encodeURIComponent(conversationId)}/polls`, {
    method: "POST",
    body: {
      question,
      options,
      allow_vote_change: Boolean(allowVoteChange),
      ...(closesAt ? { closes_at: closesAt } : {}),
    },
  }).then(unwrap);
}

export function voteChatPoll(conversationId, pollId, optionId) {
  return apiRequest(
    `/chat/conversations/${encodeURIComponent(conversationId)}/polls/${encodeURIComponent(pollId)}/vote`,
    {
      method: "POST",
      body: { option_id: optionId },
    }
  ).then(unwrap);
}

export function buildChatEventsUrl({ conversationId = null, sinceId = null } = {}) {
  const params = new URLSearchParams();
  if (conversationId) params.set("conversation_id", conversationId);
  if (sinceId) params.set("since_id", sinceId);
  const qs = params.toString();
  return `${API_BASE_URL}/chat/events${qs ? `?${qs}` : ""}`;
}
