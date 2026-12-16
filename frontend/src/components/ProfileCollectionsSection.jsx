import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  createCollection,
  fetchMyCollections,
  fetchUserCollections,
} from "../api/collectionApi";
import { getTmdbImageUrl } from "../api/movieApi";
import CollectionFormModal from "./CollectionFormModal";

export default function ProfileCollectionsSection({ userId, isOwnProfile }) {
  const [collections, setCollections] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [showCreate, setShowCreate] = useState(false);

  const loadCollections = useCallback(
    async (pageNum = 1, signal) => {
      setLoading(true);
      setError("");
      try {
        const res = isOwnProfile
          ? await fetchMyCollections({ page: pageNum, limit: 12 }, { signal })
          : await fetchUserCollections(userId, { page: pageNum, limit: 12 }, { signal });
        if (signal?.aborted) return;
        setCollections((prev) => (pageNum === 1 ? res.items || [] : [...prev, ...(res.items || [])]));
        setHasNext(Boolean(res.has_next));
        setPage(pageNum);
      } catch (err) {
        if (err?.name !== "AbortError" && !signal?.aborted) {
          setError(err?.message || "Unable to load collections.");
        }
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [userId, isOwnProfile]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadCollections(1, controller.signal);
    return () => controller.abort();
  }, [loadCollections]);

  async function handleCreate(payload) {
    const res = await createCollection(payload);
    setCollections((prev) => [res.collection, ...prev]);
  }

  return (
    <section className="stack">
      <div className="section-header">
        <h2>Collections</h2>
        <div className="row-actions">
          <Link to="/collections" className="button button-secondary">
            Browse Public Collections
          </Link>
          {isOwnProfile && (
            <button type="button" className="button" onClick={() => setShowCreate(true)}>
              New Collection
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="alert alert-error section-error" role="alert">
          <span>{error}</span>
          <button type="button" className="button button-secondary" onClick={() => loadCollections(1)}>
            Retry
          </button>
        </div>
      )}

      {loading && collections.length === 0 ? (
        <div className="card">
          <p className="muted">Loading collections...</p>
        </div>
      ) : collections.length === 0 ? (
        <div className="card stack profile-empty-state">
          <p className="muted">
            {isOwnProfile
              ? "You haven't created any collections yet. Group your favourite movies and upcoming picks!"
              : "No public collections shared yet."}
          </p>
        </div>
      ) : (
        <div className="collections-grid">
          {collections.map((col) => {
            const cover =
              getTmdbImageUrl(col.cover_image_url, "w500") ||
              getTmdbImageUrl(col.items?.[0]?.poster_path, "w342");
            return (
              <Link
                key={col.id}
                to={`/collections/${col.share_slug || col.id}`}
                className="card collection-card"
              >
                {cover ? (
                  <img src={cover} alt={col.title} className="collection-cover" loading="lazy" />
                ) : (
                  <div className="collection-cover-placeholder">No Cover</div>
                )}
                <div className="stack-xs">
                  <div className="collection-card-top">
                    <strong>{col.title}</strong>
                    <span className="badge">
                      {col.visibility === "private" ? "Private" : "Public"}
                    </span>
                  </div>
                  {col.description && (
                    <p className="muted collection-desc">{col.description}</p>
                  )}
                  <span className="muted" style={{ fontSize: "0.82rem" }}>
                    {col.items_count} {col.items_count === 1 ? "title" : "titles"}
                  </span>
                </div>
              </Link>
            );
          })}
        </div>
      )}

      {hasNext && (
        <div className="row-actions">
          <button
            type="button"
            className="button button-secondary"
            disabled={loading}
            onClick={() => loadCollections(page + 1)}
          >
            {loading ? "Loading..." : "Load More Collections"}
          </button>
        </div>
      )}

      <CollectionFormModal
        isOpen={showCreate}
        onClose={() => setShowCreate(false)}
        onSave={handleCreate}
      />
    </section>
  );
}
