import { useEffect, useRef, useState } from "react";
import { fetchActiveVerdicts } from "../api/reviewApi";

export default function InlineReviewForm({
  open,
  mode = "create",
  mediaTitle = "",
  initialReview = null,
  submitting = false,
  error = "",
  onCancel,
  onSubmit,
}) {
  const textareaRef = useRef(null);
  const [verdicts, setVerdicts] = useState([]);
  const [verdictsLoading, setVerdictsLoading] = useState(false);
  const [verdictId, setVerdictId] = useState("");
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [containsSpoilers, setContainsSpoilers] = useState(false);
  const [localError, setLocalError] = useState("");

  useEffect(() => {
    if (!open) return undefined;
    const handleKeyDown = (event) => {
      if (event.key === "Escape" && !submitting) {
        onCancel?.();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    const focusTimer = window.setTimeout(() => {
      textareaRef.current?.focus({ preventScroll: true });
    }, 180);

    return () => {
      window.clearTimeout(focusTimer);
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [open, submitting, onCancel]);

  useEffect(() => {
    if (!open) return undefined;
    let active = true;
    setLocalError("");
    setTitle(initialReview?.title || "");
    setBody(initialReview?.body || "");
    setContainsSpoilers(Boolean(initialReview?.contains_spoilers));
    setVerdictId(initialReview?.verdict_id || initialReview?.verdict?.verdict_id || "");

    setVerdictsLoading(true);
    fetchActiveVerdicts()
      .then((res) => {
        if (!active) return;
        const list = res?.data?.verdicts || [];
        const existingVerdict = initialReview?.verdict;
        if (
          existingVerdict &&
          existingVerdict.verdict_id &&
          !list.some((v) => v.verdict_id === existingVerdict.verdict_id)
        ) {
          setVerdicts([existingVerdict, ...list]);
        } else {
          setVerdicts(list);
        }
      })
      .catch(() => {
        if (!active) return;
        setVerdicts([]);
      })
      .finally(() => {
        if (active) setVerdictsLoading(false);
      });

    return () => {
      active = false;
    };
  }, [open, initialReview]);

  if (!open) return null;

  function handleSubmit(event) {
    event.preventDefault();
    if (submitting) return;
    const trimmedBody = body.trim();
    if (!trimmedBody) {
      setLocalError("Please write your review before submitting.");
      textareaRef.current?.focus({ preventScroll: true });
      return;
    }
    setLocalError("");
    onSubmit?.({
      title: title.trim(),
      body: trimmedBody,
      contains_spoilers: containsSpoilers,
      verdict_id: verdictId || null,
    });
  }

  return (
    <form
      className="cm-inline-review-form stack"
      onSubmit={handleSubmit}
      aria-label={mode === "edit" ? "Edit review form" : "Write review form"}
      data-testid="inline-review-form"
    >
      <div className="section-header">
        <h3 style={{ margin: 0 }}>
          {mode === "edit" ? "Edit Your Review" : `Review ${mediaTitle || "Title"}`}
        </h3>
        <button
          type="button"
          className="icon-button"
          onClick={onCancel}
          disabled={submitting}
          aria-label="Close review form"
        >
          &times;
        </button>
      </div>

      {(localError || error) && (
        <div className="alert alert-error" role="alert">
          {localError || error}
        </div>
      )}

      <div className="field">
        <span>Verdict</span>
        {verdictsLoading ? (
          <small className="muted">Loading verdicts...</small>
        ) : verdicts.length === 0 ? (
          <small className="muted">No verdict options available right now.</small>
        ) : (
          <div className="verdict-picker-grid">
            {verdicts.map((v) => {
              const selected = verdictId === v.verdict_id;
              return (
                <button
                  key={v.verdict_id}
                  type="button"
                  className={`verdict-option ${selected ? "is-selected" : ""}`}
                  onClick={() => setVerdictId(v.verdict_id)}
                  title={v.description || v.name}
                  aria-pressed={selected}
                >
                  {v.emoji && <span aria-hidden="true">{v.emoji}</span>}
                  <span>{v.name}</span>
                  {v.is_active === false && <small className="muted">(Archived)</small>}
                </button>
              );
            })}
          </div>
        )}
      </div>

      <label className="field">
        <span>Headline (optional)</span>
        <input
          type="text"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          maxLength={120}
          placeholder="Summarize your take in a few words..."
        />
      </label>

      <label className="field">
        <span>Your Review</span>
        <textarea
          ref={textareaRef}
          rows={4}
          value={body}
          onChange={(e) => setBody(e.target.value)}
          maxLength={5000}
          placeholder="Share what worked, what didn't, and who it's for..."
          required
        />
      </label>

      <label className="checkbox-field">
        <input
          type="checkbox"
          checked={containsSpoilers}
          onChange={(e) => setContainsSpoilers(e.target.checked)}
        />
        <span>Contains spoilers</span>
      </label>

      <div className="cm-inline-review-actions">
        <button
          type="button"
          className="button button-secondary"
          onClick={onCancel}
          disabled={submitting}
        >
          Cancel
        </button>
        <button type="submit" className="button" disabled={submitting}>
          {submitting ? "Saving..." : mode === "edit" ? "Save Changes" : "Publish Review"}
        </button>
      </div>
    </form>
  );
}
