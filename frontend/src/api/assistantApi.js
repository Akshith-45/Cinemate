import { apiRequest } from "./client";

const unwrap = (res) => res?.data ?? res;

export function sendAssistantMessage(message, history = []) {
  return apiRequest("/assistant/chat", {
    method: "POST",
    body: { message, history },
    timeoutMs: 45000,
  }).then(unwrap);
}
