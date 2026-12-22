import { memo, useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { sendAssistantMessage } from "../api/assistantApi";
import { getTmdbImageUrl } from "../api/movieApi";
import { useOptionalAuth } from "../context/AuthContext";
import { formatLongDate } from "../utils/dateFormat";

const STARTER_PROMPTS = [
  "Suggest 4 mind-bending sci-fi thrillers like Inception or Arrival",
  "I want a feel-good Hindi comedy-drama for tonight",
  "Recommend underrated horror movies with great atmosphere",
  "What should I watch next based on my CineMate history?",
];

const CHAT_STORAGE_KEY = "cinemate:assistant:history";
const MAX_PERSISTED_MESSAGES = 20;

function buildWelcomeMessage(isAuthenticated) {
  return {
    id: "welcome",
    role: "assistant",
    content: isAuthenticated
      ? "Ask me for movie or TV recommendations by mood, genre, director, or vibe — I'll use your CineMate taste profile and link directly to real titles."
      : "Ask me for movie or TV recommendations by mood, genre, director, or vibe. Sign in anytime for personalised picks from your watch history.",
    recommendations: [],
    meta: null,
    animateReveal: false,
  };
}

function loadStoredMessages(isAuthenticated) {
  try {
    const raw = window.sessionStorage?.getItem(CHAT_STORAGE_KEY);
    if (!raw) return [buildWelcomeMessage(isAuthenticated)];
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed) && parsed.length > 0) {
      return parsed.slice(-MAX_PERSISTED_MESSAGES).map((m) => ({ ...m, animateReveal: false }));
    }
  } catch {
    // Ignore storage errors in restricted environments
  }
  return [buildWelcomeMessage(isAuthenticated)];
}

function ProgressiveReplyText({ text, animate }) {
  const prefersReduced =
    typeof window !== "undefined" &&
    window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
  const isTestEnv = import.meta.env?.MODE === "test";
  const shouldAnimate = Boolean(animate) && !prefersReduced && !isTestEnv && text.length > 24;

  const [visibleLen, setVisibleLen] = useState(() => (shouldAnimate ? 0 : text.length));

  useEffect(() => {
    if (!shouldAnimate) {
      setVisibleLen(text.length);
      return undefined;
    }
    setVisibleLen(0);
    const step = Math.max(8, Math.ceil(text.length / 18));
    const timer = window.setInterval(() => {
      setVisibleLen((prev) => {
        const next = prev + step;
        if (next >= text.length) {
          window.clearInterval(timer);
          return text.length;
        }
        return next;
      });
    }, 24);
    return () => window.clearInterval(timer);
  }, [text, shouldAnimate]);

  return (
    <p style={{ margin: "0.35rem 0 0", whiteSpace: "pre-line" }}>
      {text.slice(0, visibleLen)}
    </p>
  );
}

const AssistantMessageBubble = memo(function AssistantMessageBubble({ msg }) {
  return (
    <div className={`assistant-bubble ${msg.role === "user" ? "is-user" : "is-assistant"}`}>
      <div className="assistant-bubble-header">
        <strong>{msg.role === "user" ? "You" : "CineMate AI"}</strong>
        {msg.meta && (
          <span className="muted" style={{ fontSize: "0.75rem" }}>
            {msg.meta.personalized ? "Personalised · " : ""}
            {msg.meta.providerStatus === "fallback"
              ? "Catalog fallback"
              : `via ${msg.meta.providerUsed}`}
          </span>
        )}
      </div>

      {msg.role === "assistant" ? (
        <ProgressiveReplyText text={msg.content} animate={msg.animateReveal} />
      ) : (
        <p style={{ margin: "0.35rem 0 0", whiteSpace: "pre-line" }}>{msg.content}</p>
      )}

      {msg.recommendations && msg.recommendations.length > 0 && (
        <div className="assistant-recs-grid">
          {msg.recommendations.map((rec) => {
            const poster = getTmdbImageUrl(rec.poster_path, "w185");
            const path = rec.media_type === "tv" ? `/tv/${rec.tmdb_id}` : `/movies/${rec.tmdb_id}`;
            const year = rec.release_date ? formatLongDate(rec.release_date, "") : "";
            return (
              <Link key={`${rec.media_type}:${rec.tmdb_id}`} to={path} className="assistant-rec-card">
                {poster ? (
                  <img
                    src={poster}
                    alt={rec.title}
                    className="assistant-rec-poster"
                    loading="lazy"
                    decoding="async"
                  />
                ) : (
                  <div className="assistant-rec-poster assistant-rec-placeholder">No Poster</div>
                )}
                <div className="stack-xs" style={{ minWidth: 0 }}>
                  <strong>{rec.title}</strong>
                  <span className="muted" style={{ fontSize: "0.78rem" }}>
                    {rec.media_type === "tv" ? "TV Show" : "Movie"}
                    {year ? ` · ${year}` : ""}
                    {rec.vote_average ? ` · ★ ${Number(rec.vote_average).toFixed(1)}` : ""}
                  </span>
                  {rec.reason && (
                    <span className="muted" style={{ fontSize: "0.8rem" }}>
                      {rec.reason}
                    </span>
                  )}
                </div>
              </Link>
            );
          })}
        </div>
      )}
    </div>
  );
});

export default function AssistantPage() {
  const { isAuthenticated } = useOptionalAuth();
  const [messages, setMessages] = useState(() => loadStoredMessages(isAuthenticated));
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [lastFailedPrompt, setLastFailedPrompt] = useState("");
  const messagesEndRef = useRef(null);

  useEffect(() => {
    try {
      const toStore = messages
        .slice(-MAX_PERSISTED_MESSAGES)
        .map(({ animateReveal, ...rest }) => rest);
      window.sessionStorage?.setItem(CHAT_STORAGE_KEY, JSON.stringify(toStore));
    } catch {
      // Ignore storage errors
    }
  }, [messages]);

  useEffect(() => {
    if (messages.length <= 1 && !loading) return;
    const prefersReduced =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
    messagesEndRef.current?.scrollIntoView?.({
      behavior: prefersReduced ? "auto" : "smooth",
      block: "end",
    });
  }, [messages.length, loading]);

  const handleSend = useCallback(
    async (rawText, { isRetry = false } = {}) => {
      const text = (rawText ?? input).trim();
      if (!text || loading) return;

      setError("");
      setLastFailedPrompt("");
      const historyPayload = messages
        .filter((m) => m.role === "user" || m.role === "assistant")
        .slice(-6)
        .map((m) => ({ role: m.role, content: m.content }));

      if (!isRetry) {
        const userMsg = {
          id: `u-${Date.now()}`,
          role: "user",
          content: text,
        };
        setMessages((prev) => [...prev, userMsg]);
        if (rawText === undefined) setInput("");
      }
      setLoading(true);

      try {
        const res = await sendAssistantMessage(text, historyPayload);
        setMessages((prev) => [
          ...prev,
          {
            id: `a-${Date.now()}`,
            role: "assistant",
            content: res.reply || "Here are some picks for you.",
            recommendations: res.recommendations || [],
            meta: {
              providerUsed: res.provider_used,
              providerStatus: res.provider_status,
              personalized: res.personalized,
            },
            animateReveal: true,
          },
        ]);
      } catch (err) {
        setLastFailedPrompt(text);
        setError(err?.message || "CineMate AI Assistant is temporarily unavailable.");
      } finally {
        setLoading(false);
      }
    },
    [input, loading, messages]
  );

  function handleClearChat() {
    setError("");
    setLastFailedPrompt("");
    const fresh = [buildWelcomeMessage(isAuthenticated)];
    setMessages(fresh);
    try {
      window.sessionStorage?.removeItem(CHAT_STORAGE_KEY);
    } catch {
      // Ignore storage errors
    }
  }

  return (
    <div className="stack-lg">
      <div className="page-header">
        <div>
          <h1>CineMate AI Assistant</h1>
          <p className="muted">
            Conversational movie &amp; TV discovery grounded in live TMDB records and your CineMate taste.
          </p>
        </div>
        {messages.length > 1 && (
          <button
            type="button"
            className="button button-secondary"
            disabled={loading}
            onClick={handleClearChat}
          >
            Clear Chat
          </button>
        )}
      </div>

      <div className="pill-row" aria-label="Example prompts">
        {STARTER_PROMPTS.map((prompt) => (
          <button
            key={prompt}
            type="button"
            className="pill"
            disabled={loading}
            onClick={() => handleSend(prompt)}
          >
            {prompt}
          </button>
        ))}
      </div>

      {error && (
        <div className="alert alert-error section-error" role="alert">
          <span>{error}</span>
          {lastFailedPrompt && (
            <button
              type="button"
              className="button button-secondary"
              disabled={loading}
              onClick={() => handleSend(lastFailedPrompt, { isRetry: true })}
            >
              Retry
            </button>
          )}
        </div>
      )}

      <div className="card assistant-chat-box stack">
        <div className="assistant-messages stack">
          {messages.map((msg, idx) => (
            <AssistantMessageBubble key={msg.id || idx} msg={msg} />
          ))}

          {loading && (
            <div className="assistant-bubble is-assistant" aria-live="polite">
              <strong>CineMate AI</strong>
              <p className="muted cm-typing-row" style={{ margin: "0.35rem 0 0" }}>
                <span>Searching CineMate &amp; thinking</span>
                <span className="cm-typing-dots" aria-hidden="true">
                  <span />
                  <span />
                  <span />
                </span>
              </p>
            </div>
          )}
          <div ref={messagesEndRef} aria-hidden="true" />
        </div>

        <form
          className="assistant-input-row"
          onSubmit={(e) => {
            e.preventDefault();
            handleSend();
          }}
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask for movies by mood, genre, actor, director, or vibe..."
            aria-label="Message CineMate AI Assistant"
            maxLength={800}
            disabled={loading}
          />
          <button type="submit" className="button" disabled={loading || !input.trim()}>
            {loading ? "Sending..." : "Ask AI"}
          </button>
        </form>
      </div>
    </div>
  );
}
