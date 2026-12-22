import { useState } from "react";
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

export default function AssistantPage() {
  const { isAuthenticated } = useOptionalAuth();
  const [messages, setMessages] = useState([
    {
      role: "assistant",
      content: isAuthenticated
        ? "Ask me for movie or TV recommendations by mood, genre, director, or vibe — I'll use your CineMate taste profile and link directly to real titles."
        : "Ask me for movie or TV recommendations by mood, genre, director, or vibe. Sign in anytime for personalised picks from your watch history.",
      recommendations: [],
      meta: null,
    },
  ]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleSend(rawText) {
    const text = (rawText ?? input).trim();
    if (!text || loading) return;

    setError("");
    const userMsg = { role: "user", content: text };
    const historyPayload = messages
      .filter((m) => m.role === "user" || m.role === "assistant")
      .slice(-6)
      .map((m) => ({ role: m.role, content: m.content }));

    setMessages((prev) => [...prev, userMsg]);
    if (rawText === undefined) setInput("");
    setLoading(true);

    try {
      const res = await sendAssistantMessage(text, historyPayload);
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: res.reply || "Here are some picks for you.",
          recommendations: res.recommendations || [],
          meta: {
            providerUsed: res.provider_used,
            providerStatus: res.provider_status,
            personalized: res.personalized,
          },
        },
      ]);
    } catch (err) {
      setError(err?.message || "CineMate AI Assistant is temporarily unavailable.");
    } finally {
      setLoading(false);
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
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}

      <div className="card assistant-chat-box stack">
        <div className="assistant-messages stack">
          {messages.map((msg, idx) => (
            <div
              key={idx}
              className={`assistant-bubble ${msg.role === "user" ? "is-user" : "is-assistant"}`}
            >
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
              <p style={{ margin: "0.35rem 0 0", whiteSpace: "pre-line" }}>{msg.content}</p>

              {msg.recommendations && msg.recommendations.length > 0 && (
                <div className="assistant-recs-grid">
                  {msg.recommendations.map((rec) => {
                    const poster = getTmdbImageUrl(rec.poster_path, "w185");
                    const path = rec.media_type === "tv" ? `/tv/${rec.tmdb_id}` : `/movies/${rec.tmdb_id}`;
                    const year = rec.release_date ? formatLongDate(rec.release_date, "") : "";
                    return (
                      <Link key={`${rec.media_type}:${rec.tmdb_id}`} to={path} className="assistant-rec-card">
                        {poster ? (
                          <img src={poster} alt={rec.title} className="assistant-rec-poster" loading="lazy" />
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
          ))}

          {loading && (
            <div className="assistant-bubble is-assistant">
              <strong>CineMate AI</strong>
              <p className="muted" style={{ margin: "0.35rem 0 0" }}>
                Searching CineMate &amp; thinking...
              </p>
            </div>
          )}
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
