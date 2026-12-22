import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  deleteCollection,
  fetchCollectionDetail,
  removeCollectionItem,
  reorderCollectionItems,
  updateCollection,
} from "../api/collectionApi";
import { getTmdbImageUrl } from "../api/movieApi";
import CollectionFormModal from "../components/CollectionFormModal";

export default function CollectionDetailPage() {
  const { collectionRef } = useParams();
  const navigate = useNavigate();
  const [collection, setCollection] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [actionError, setActionError] = useState("");
  const [copied, setCopied] = useState(false);
  const [busyKey, setBusyKey] = useState("");
  const [showEdit, setShowEdit] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const loadDetail = useCallback(
    async (signal) => {
      setLoading(true);
      setError("");
      try {
        const res = await fetchCollectionDetail(collectionRef, { signal });
        if (!signal?.aborted) {
          setCollection(res.collection);
        }
      } catch (err) {
        if (err?.name !== "AbortError" && !signal?.aborted) {
          setError(err?.message || "Unable to load collection.");
        }
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [collectionRef]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadDetail(controller.signal);
    return () => controller.abort();
  }, [loadDetail]);

  async function handleCopyShareLink() {
    if (!collection) return;
    const url = `${window.location.origin}/collections/${collection.share_slug || collection.id}`;
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2500);
    } catch {
      setActionError(`Share link: ${url}`);
    }
  }

  async function handleEditSave(payload) {
    const res = await updateCollection(collection.id, payload);
    setCollection(res.collection);
  }

  async function handleDelete() {
    if (!collection) return;
    setDeleting(true);
    setActionError("");
    try {
      await deleteCollection(collection.id);
      navigate("/collections");
    } catch (err) {
      setActionError(err?.message || "Unable to delete collection.");
      setDeleting(false);
    }
  }

  async function handleRemoveItem(item) {
    const key = `${item.media_type}:${item.tmdb_id}`;
    setBusyKey(key);
    setActionError("");
    try {
      const res = await removeCollectionItem(collection.id, item.tmdb_id, item.media_type);
      setCollection(res.collection);
    } catch (err) {
      setActionError(err?.message || "Unable to remove item.");
    } finally {
      setBusyKey("");
    }
  }

  async function handleMove(index, direction) {
    if (!collection) return;
    const targetIndex = index + direction;
    const items = [...(collection.items || [])];
    if (targetIndex < 0 || targetIndex >= items.length) return;
    const [moved] = items.splice(index, 1);
    items.splice(targetIndex, 0, moved);

    setBusyKey(`${moved.media_type}:${moved.tmdb_id}`);
    setActionError("");
    try {
      const res = await reorderCollectionItems(
        collection.id,
        items.map((it) => ({ tmdb_id: it.tmdb_id, media_type: it.media_type }))
      );
      setCollection(res.collection);
    } catch (err) {
      setActionError(err?.message || "Unable to reorder items.");
    } finally {
      setBusyKey("");
    }
  }

  if (loading) {
    return (
      <div className="card">
        <p className="muted">Loading collection...</p>
      </div>
    );
  }

  if (error || !collection) {
    return (
      <div className="stack">
        <Link to="/collections" className="cm-back-link">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <line x1="19" y1="12" x2="5" y2="12" />
            <polyline points="12 19 5 12 12 5" />
          </svg>
          <span>Back to Collections</span>
        </Link>
        <div className="alert alert-error section-error" role="alert">
          <span>{error || "Collection not found."}</span>
          <button type="button" className="button button-secondary" onClick={() => loadDetail()}>
            Retry
          </button>
        </div>
      </div>
    );
  }

  const coverUrl =
    getTmdbImageUrl(collection.cover_image_url, "w780") ||
    getTmdbImageUrl(collection.items?.[0]?.poster_path, "w500");

  return (
    <div className="stack-lg">
      <div>
        <Link to="/collections" className="cm-back-link">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <line x1="19" y1="12" x2="5" y2="12" />
            <polyline points="12 19 5 12 12 5" />
          </svg>
          <span>Back to Collections</span>
        </Link>
      </div>

      <section className="card stack">
        <div className="collection-detail-hero">
          {coverUrl ? (
            <img src={coverUrl} alt={collection.title} className="collection-detail-cover" />
          ) : (
            <div className="collection-detail-cover collection-cover-placeholder">No Cover</div>
          )}

          <div className="stack">
            <div className="collection-card-top">
              <h1 style={{ margin: 0 }}>{collection.title}</h1>
              <span className="badge">
                {collection.visibility === "private" ? "Private" : "Public"}
              </span>
            </div>

            {collection.description && <p className="overview-text">{collection.description}</p>}

            <div className="muted" style={{ fontSize: "0.9rem" }}>
              {collection.items_count} {collection.items_count === 1 ? "title" : "titles"}
              {collection.owner && (
                <>
                  {" · Curated by "}
                  <Link to={`/users/${collection.owner.id}`} className="nav-link">
                    {collection.owner.username
                      ? `@${collection.owner.username}`
                      : collection.owner.display_name || "CineMate User"}
                  </Link>
                </>
              )}
            </div>

            <div className="row-actions">
              {collection.visibility === "public" && (
                <button type="button" className="button button-secondary" onClick={handleCopyShareLink}>
                  {copied ? "Link Copied!" : "Copy Share Link"}
                </button>
              )}
              {collection.is_owner && (
                <>
                  <button type="button" className="button button-secondary" onClick={() => setShowEdit(true)}>
                    Edit Collection
                  </button>
                  <button
                    type="button"
                    className="button button-danger"
                    disabled={deleting}
                    onClick={handleDelete}
                  >
                    {deleting ? "Deleting..." : "Delete Collection"}
                  </button>
                </>
              )}
            </div>
          </div>
        </div>
      </section>

      {actionError && (
        <div className="alert alert-error" role="alert">
          {actionError}
        </div>
      )}

      {collection.items.length === 0 ? (
        <div className="card empty-state">
          <p className="muted">
            This collection has no titles yet. Open any movie or TV show and click &ldquo;Add to Collection&rdquo;.
          </p>
        </div>
      ) : (
        <div className="stack-sm">
          {collection.items.map((item, idx) => {
            const itemKey = `${item.media_type}:${item.tmdb_id}`;
            const posterUrl = getTmdbImageUrl(item.poster_path, "w185");
            const detailPath = item.media_type === "tv" ? `/tv/${item.tmdb_id}` : `/movies/${item.tmdb_id}`;
            return (
              <article key={itemKey} className="card collection-item-row">
                <div className="collection-item-main">
                  <span className="muted collection-item-pos">#{idx + 1}</span>
                  <Link to={detailPath} className="collection-item-link">
                    {posterUrl ? (
                      <img src={posterUrl} alt={item.title || "Poster"} className="collection-item-thumb" />
                    ) : (
                      <div className="collection-item-thumb movie-poster-fallback">N/A</div>
                    )}
                    <div>
                      <strong>{item.title || `TMDB #${item.tmdb_id}`}</strong>
                      <div className="muted" style={{ fontSize: "0.85rem" }}>
                        {item.media_type === "tv" ? "TV Show" : "Movie"}
                        {item.release_year ? ` · ${item.release_year}` : ""}
                      </div>
                    </div>
                  </Link>
                </div>

                {collection.is_owner && (
                  <div className="row-actions">
                    <button
                      type="button"
                      className="button button-secondary"
                      disabled={idx === 0 || busyKey === itemKey}
                      onClick={() => handleMove(idx, -1)}
                      aria-label={`Move ${item.title || item.tmdb_id} up`}
                    >
                      Up
                    </button>
                    <button
                      type="button"
                      className="button button-secondary"
                      disabled={idx === collection.items.length - 1 || busyKey === itemKey}
                      onClick={() => handleMove(idx, 1)}
                      aria-label={`Move ${item.title || item.tmdb_id} down`}
                    >
                      Down
                    </button>
                    <button
                      type="button"
                      className="button button-danger"
                      disabled={busyKey === itemKey}
                      onClick={() => handleRemoveItem(item)}
                    >
                      Remove
                    </button>
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}

      <CollectionFormModal
        isOpen={showEdit}
        initialCollection={collection}
        onClose={() => setShowEdit(false)}
        onSave={handleEditSave}
      />
    </div>
  );
}
