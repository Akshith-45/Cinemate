export function formatMessagePreview(message) {
  if (!message) return "";
  if (message.is_deleted) return "Message deleted";
  if (message.message_type === "poll" || message.poll) return "Created a poll";

  const text = String(message.content || "").trim();
  if (text) return text.slice(0, 120);

  const atts = Array.isArray(message.attachments) ? message.attachments : [];
  if (atts.length > 0) {
    const attType = String(atts[0]?.type || "").toLowerCase();
    if (attType === "movie") return "Shared a movie";
    if (attType === "tv") return "Shared a TV show";
    if (attType === "gif") return "Sent a GIF";
    return "Sent an attachment";
  }

  return "";
}

export function formatConversationPreview(conv) {
  const raw = String(conv?.last_message?.preview || "").trim();
  const msgType = String(conv?.last_message?.message_type || "text").toLowerCase();
  if (msgType === "poll") return "Created a poll";
  const upper = raw.toUpperCase();
  if (upper.startsWith("[GIF]")) return "Sent a GIF";
  if (upper.startsWith("[MOVIE]")) return "Shared a movie";
  if (upper.startsWith("[TV]")) return "Shared a TV show";
  if (
    upper.startsWith("[LINK]") ||
    upper.startsWith("[ATTACHMENT]") ||
    upper.startsWith("[FILE]") ||
    upper.startsWith("[IMAGE]")
  ) {
    return "Sent an attachment";
  }
  return raw;
}
