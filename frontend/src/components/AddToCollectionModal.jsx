import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import {
  addCollectionItem,
  createCollection,
  fetchMyCollections,
} from "../api/collectionApi";

export default function AddToCollectionModal({
  isOpen,
  onClose,
  tmdbId,
  mediaType = "movie",
  title = "",
  releaseYear = null,
  posterPath = null,
  genreIds = [],
}) {
  const [collections, setCollections] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [successMsg, setSuccessMsg] = useState("");
  const [busyId, setBusyId] = useState("");
  const [newTitle, setNewTitle] = useState("");
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    if (!isOpen) return;
    const controller = new AbortController();
    setLoading(true);
    setError("");
    setSuccessMsg("");
    fetchMyCollections({ page: 1, limit: 50 }, { signal: controller.signal })
      .then((res) => {
        if (!controller.signal.aborted) {
          setCollections(res.items || []);
        }
      })
      .catch((err) => {
        if (err?.name !== "AbortError" && !controller.signal.aborted) {
          setError(err?.message || "Unable to load your collections.");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [isOpen]);

  if (!isOpen) return null;

  async function handleAddTo(collectionId) {
    setBusyId(collectionId);
    setError("");
    setSuccessMsg("");
    try {
      const res = await addCollectionItem(collectionId, {
        tmdb_id: Number(tmdbId),
        media_type: mediaType,
        title,
        release_year: releaseYear,
        poster_path: posterPath,
        genre_ids: genreIds,
      });
      const updated = res.collection;
      setCollections((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      setSuccessMsg(`Added "${title || "title"}" to "${updated.title}".`);
    } catch (err) {
      setError(err?.message || "Unable to add title to collection.");
    } finally {
      setBusyId("");
    }
  }

  async function handleQuickCreate(event) {
    event.preventDefault();
    if (newTitle.trim().length < 2) {
      setError("Collection title must be at least 2 characters.");
      return;
    }
    setCreating(true);
    setError("");
    setSuccessMsg("");
    try {
      const createdRes = await createCollection({
        title: newTitle.trim(),
        visibility: "public",
      });
      const col = createdRes.collection;
      const addedRes = await addCollectionItem(col.id, {
        tmdb_id: Number(tmdbId),
        media_type: mediaType,
        title,
        release_year: releaseYear,
        poster_path: posterPath,
        genre_ids: genreIds,
      });
      const updated = addedRes.collection;
      setCollections((prev) => [updated, ...prev]);
      setNewTitle("");
      setSuccessMsg(`Created "${updated.title}" and added "${title || "title"}".`);
    } catch (err) {
      setError(err?.message || "Unable to create collection.");
    } finally {
      setCreating(false);
    }
  }

  const modalContent = (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="add-to-collection-title">
      <div className="modal-panel card stack">
        <div className="section-header">
          <h2 id="add-to-collection-title">Add to Collection</h2>
          <button type="button" className="button button-secondary" onClick={onClose}>
            Close
          </button>
        </div>

        {error && (
          <div className="alert alert-error" role="alert">
            {error}
          </div>
        )}
        {successMsg && (
          <div className="alert alert-success" role="status">
            {successMsg}
          </div>
        )}

        <form className="inline-add-row" onSubmit={handleQuickCreate}>
          <input
            type="text"
            value={newTitle}
            onChange={(e) => setNewTitle(e.target.value)}
            placeholder="Quick create new collection..."
            maxLength={100}
          />
          <button type="submit" className="button" disabled={creating}>
            {creating ? "Creating..." : "Create & Add"}
          </button>
        </form>

        {loading ? (
          <p className="muted">Loading your collections...</p>
        ) : collections.length === 0 ? (
          <p className="muted">You do not have any collections yet. Create one above!</p>
        ) : (
          <div className="stack-xs">
            {collections.map((col) => {
              const alreadyAdded = (col.items || []).some(
                (it) => Number(it.tmdb_id) === Number(tmdbId) && it.media_type === mediaType
              );
              return (
                <div key={col.id} className="activity-list-row card">
                  <div>
                    <strong>{col.title}</strong>
                    <div className="muted" style={{ fontSize: "0.82rem" }}>
                      {col.visibility === "private" ? "Private" : "Public"} &middot; {col.items_count} titles
                    </div>
                  </div>
                  <button
                    type="button"
                    className={`button ${alreadyAdded ? "button-secondary" : ""}`}
                    disabled={alreadyAdded || busyId === col.id}
                    onClick={() => handleAddTo(col.id)}
                  >
                    {alreadyAdded ? "Added" : busyId === col.id ? "Adding..." : "Add"}
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );

  return typeof document !== "undefined" ? createPortal(modalContent, document.body) : modalContent;
}
