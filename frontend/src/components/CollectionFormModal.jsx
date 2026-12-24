import { useEffect, useState } from "react";
import { createPortal } from "react-dom";

export default function CollectionFormModal({
  isOpen,
  initialCollection = null,
  onClose,
  onSave,
}) {
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [coverImageUrl, setCoverImageUrl] = useState("");
  const [visibility, setVisibility] = useState("public");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!isOpen) return;
    setTitle(initialCollection?.title || "");
    setDescription(initialCollection?.description || "");
    setCoverImageUrl(initialCollection?.cover_image_url || "");
    setVisibility(initialCollection?.visibility || "public");
    setError("");
  }, [isOpen, initialCollection]);

  if (!isOpen) return null;

  async function handleSubmit(event) {
    event.preventDefault();
    if (title.trim().length < 2) {
      setError("Collection title must be at least 2 characters.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      await onSave({
        title: title.trim(),
        description: description.trim(),
        cover_image_url: coverImageUrl.trim(),
        visibility,
      });
      onClose();
    } catch (err) {
      setError(err?.message || "Unable to save collection.");
    } finally {
      setSaving(false);
    }
  }

  const modalContent = (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="collection-modal-title">
      <div className="modal-panel card stack">
        <div className="section-header">
          <h2 id="collection-modal-title">
            {initialCollection ? "Edit Collection" : "Create Collection"}
          </h2>
          <button type="button" className="button button-secondary" onClick={onClose} disabled={saving}>
            Close
          </button>
        </div>

        {error && (
          <div className="alert alert-error" role="alert">
            {error}
          </div>
        )}

        <form className="stack" onSubmit={handleSubmit}>
          <label className="stack-xs">
            <span>Title</span>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Late Night Neo-Noir"
              maxLength={100}
              required
            />
          </label>

          <label className="stack-xs">
            <span>Description</span>
            <textarea
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="What brings these titles together?"
              maxLength={500}
            />
          </label>

          <label className="stack-xs">
            <span>Cover Image URL (optional HTTPS URL)</span>
            <input
              type="url"
              value={coverImageUrl}
              onChange={(e) => setCoverImageUrl(e.target.value)}
              placeholder="https://image.tmdb.org/t/p/w780/..."
              maxLength={500}
            />
          </label>

          <label className="stack-xs">
            <span>Visibility</span>
            <select value={visibility} onChange={(e) => setVisibility(e.target.value)}>
              <option value="public">Public (anyone with link or browsing can view)</option>
              <option value="private">Private (only you can view)</option>
            </select>
          </label>

          <div className="row-actions">
            <button type="submit" className="button" disabled={saving}>
              {saving ? "Saving..." : initialCollection ? "Save Changes" : "Create Collection"}
            </button>
            <button type="button" className="button button-secondary" onClick={onClose} disabled={saving}>
              Cancel
            </button>
          </div>
        </form>
      </div>
    </div>
  );

  return typeof document !== "undefined" ? createPortal(modalContent, document.body) : modalContent;
}
