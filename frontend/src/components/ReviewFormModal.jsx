import { useEffect, useState } from "react";
import { fetchActiveVerdicts } from "../api/reviewApi";

export default function ReviewFormModal({
  open,
  mode = "create",
  mediaTitle = "",
  initialReview = null,
  submitting = false,
  error = "",
  onClose,
  onSubmit,
}) {
  const [verdicts, setVerdicts] = useState([]);
  const [verdictsLoading, setVerdictsLoading] = useState(false);
  const [verdictId, setVerdictId] = useState("");
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [containsSpoilers, setContainsSpoilers] = useState(false);
  const [localError, setLocalError] = useState("");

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
        // Preserve a disabled verdict if this existing review was assigned to it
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
    const trimmedBody = body.trim();
    if (!trimmedBody) {
      setLocalError("Please write your review before submitting.");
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
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Review editor">
      <form className="modal-panel card stack" onSubmit={handleSubmit}>
        <div className="section-header">
          <h2>{mode === "edit" ? "Edit Review" : `Review ${mediaTitle || "Title"}`}</h2>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close">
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
            rows={5}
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

        <div className="modal-actions">
          <button type="button" className="button button-secondary" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="button" disabled={submitting}>
            {submitting ? "Saving..." : mode === "edit" ? "Save Changes" : "Publish Review"}
          </button>
        </div>
      </form>
    </div>
  );
}
