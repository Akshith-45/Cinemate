import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  createCollection,
  fetchMyCollections,
  fetchPublicCollections,
} from "../api/collectionApi";
import { getTmdbImageUrl } from "../api/movieApi";
import CollectionFormModal from "../components/CollectionFormModal";
import { useAuth } from "../context/AuthContext";

export default function CollectionsPage() {
  const { isAuthenticated } = useAuth();
  const [tab, setTab] = useState("public");
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [items, setItems] = useState([]);
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [showCreate, setShowCreate] = useState(false);

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedSearch(searchInput.trim()), 300);
    return () => clearTimeout(timer);
  }, [searchInput]);

  const loadCollections = useCallback(
    async (pageNum = 1, signal) => {
      setLoading(true);
      setError("");
      try {
        const res =
          tab === "mine" && isAuthenticated
            ? await fetchMyCollections({ page: pageNum, limit: 12 }, { signal })
            : await fetchPublicCollections(
                { search: debouncedSearch, page: pageNum, limit: 12 },
                { signal }
              );
        if (signal?.aborted) return;
        setItems((prev) => (pageNum === 1 ? res.items || [] : [...prev, ...(res.items || [])]));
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
    [tab, debouncedSearch, isAuthenticated]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadCollections(1, controller.signal);
    return () => controller.abort();
  }, [loadCollections]);

  async function handleCreate(payload) {
    const res = await createCollection(payload);
    if (tab === "mine" || res.collection?.visibility === "public") {
      setItems((prev) => [res.collection, ...prev]);
    }
  }

  return (
    <div className="stack-lg">
      <div className="page-header">
        <div>
          <h1>Collections</h1>
          <p className="muted">
            Curated movie and TV lists created by you and the CineMate community.
          </p>
        </div>
        {isAuthenticated && (
          <button type="button" className="button" onClick={() => setShowCreate(true)}>
            Create Collection
          </button>
        )}
      </div>

      <div className="card stack">
        <div className="section-header">
          <div className="pill-row" role="tablist" aria-label="Collection scope">
            <button
              type="button"
              role="tab"
              aria-selected={tab === "public"}
              className={`pill ${tab === "public" ? "pill-active" : ""}`}
              onClick={() => setTab("public")}
            >
              Browse Public
            </button>
            {isAuthenticated && (
              <button
                type="button"
                role="tab"
                aria-selected={tab === "mine"}
                className={`pill ${tab === "mine" ? "pill-active" : ""}`}
                onClick={() => setTab("mine")}
              >
                My Collections
              </button>
            )}
          </div>

          {tab === "public" && (
            <input
              type="search"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search public collections..."
              aria-label="Search public collections"
              style={{ maxWidth: "300px", width: "100%" }}
            />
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

      {loading && items.length === 0 ? (
        <div className="card">
          <p className="muted">Loading collections...</p>
        </div>
      ) : items.length === 0 ? (
        <div className="card empty-state">
          <p className="muted">
            {tab === "mine"
              ? "You have not created any collections yet."
              : debouncedSearch
                ? `No public collections matched "${debouncedSearch}".`
                : "No public collections available yet."}
          </p>
        </div>
      ) : (
        <div className="collections-grid">
          {items.map((col) => {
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
                  <div className="muted" style={{ fontSize: "0.82rem" }}>
                    {col.items_count} {col.items_count === 1 ? "title" : "titles"}
                    {col.owner?.display_name || col.owner?.username
                      ? ` · by ${col.owner.username ? `@${col.owner.username}` : col.owner.display_name}`
                      : ""}
                  </div>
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
            {loading ? "Loading..." : "Load More"}
          </button>
        </div>
      )}

      <CollectionFormModal
        isOpen={showCreate}
        onClose={() => setShowCreate(false)}
        onSave={handleCreate}
      />
    </div>
  );
}
