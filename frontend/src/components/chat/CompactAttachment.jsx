import { memo, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { fetchGiphyGifById } from "../../api/giphyApi";
import { fetchMovieDetails, fetchTvDetails, getTmdbImageUrl } from "../../api/movieApi";

function GifAttachment({ attachment, resolvedGif, gifResolving = false }) {
  const provider = String(attachment.provider || "giphy").toLowerCase();
  const legacyUrl = attachment.preview_url || attachment.url || "";
  const hasBatchProp = resolvedGif !== undefined;
  const batchedUrl = resolvedGif?.url || resolvedGif?.preview_url || "";

  const [fallbackUrl, setFallbackUrl] = useState(legacyUrl);
  const [fallbackLoading, setFallbackLoading] = useState(
    Boolean(!hasBatchProp && !legacyUrl && provider === "giphy" && attachment.provider_id)
  );
  const [fallbackFailed, setFallbackFailed] = useState(false);

  useEffect(() => {
    if (hasBatchProp || legacyUrl) {
      setFallbackLoading(false);
      return undefined;
    }
    if (provider !== "giphy" || !attachment.provider_id) {
      setFallbackLoading(false);
      setFallbackFailed(true);
      return undefined;
    }

    const controller = new AbortController();
    setFallbackLoading(true);
    setFallbackFailed(false);

    fetchGiphyGifById(attachment.provider_id, { signal: controller.signal })
      .then((item) => {
        if (controller.signal.aborted) return;
        const nextUrl = item?.url || item?.preview_url || "";
        if (nextUrl) {
          setFallbackUrl(nextUrl);
        } else {
          setFallbackFailed(true);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setFallbackFailed(true);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setFallbackLoading(false);
        }
      });

    return () => {
      controller.abort();
    };
  }, [hasBatchProp, legacyUrl, provider, attachment.provider_id]);

  const activeUrl = legacyUrl || (hasBatchProp ? batchedUrl : fallbackUrl);
  const isLoading = !activeUrl && (hasBatchProp ? gifResolving : fallbackLoading);
  const isFailed = !activeUrl && !isLoading && (hasBatchProp || fallbackFailed);
  const attributionLabel = provider === "giphy" ? "Powered by GIPHY" : provider.toUpperCase();

  return (
    <div className="cm-chat-attachment cm-chat-attachment-gif">
      {activeUrl ? (
        <img
          src={activeUrl}
          alt={attachment.title || "GIF"}
          className="cm-chat-gif-img"
          width={attachment.width || undefined}
          height={attachment.height || undefined}
          loading="lazy"
          decoding="async"
        />
      ) : (
        <div
          className="cm-chat-gif-fallback muted"
          style={{
            minHeight: "110px",
            minWidth: "160px",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: "0.75rem",
            fontSize: "0.78rem",
            textAlign: "center",
          }}
        >
          {isLoading ? "Loading GIF..." : isFailed ? attachment.title || "GIF unavailable" : "GIF"}
        </div>
      )}
      <span className="cm-chat-gif-tag">{attributionLabel}</span>
    </div>
  );
}

function MediaAttachment({ attachment, type }) {
  const initialPoster = attachment.poster_path || attachment.poster_url || "";
  const [hydrated, setHydrated] = useState(null);
  const [imgFailed, setImgFailed] = useState(false);

  useEffect(() => {
    setImgFailed(false);
    if (initialPoster || !attachment.tmdb_id) {
      setHydrated(null);
      return undefined;
    }
    const controller = new AbortController();
    const loader = type === "tv" ? fetchTvDetails : fetchMovieDetails;
    loader(attachment.tmdb_id, {}, { signal: controller.signal })
      .then((res) => {
        if (controller.signal.aborted) return;
        const data = res?.data || res;
        if (data && typeof data === "object") {
          setHydrated(data);
        }
      })
      .catch(() => {
        // Keep graceful fallback if TMDB/backend lookup fails
      });
    return () => controller.abort();
  }, [initialPoster, attachment.tmdb_id, type]);

  const effectivePoster = initialPoster || hydrated?.poster_path || "";
  const posterUrl = effectivePoster.startsWith("http")
    ? effectivePoster
    : getTmdbImageUrl(effectivePoster, "w185");
  const detailPath =
    attachment.detail_path || (type === "tv" ? `/tv/${attachment.tmdb_id}` : `/movies/${attachment.tmdb_id}`);
  const title = attachment.title || hydrated?.title || hydrated?.name || (type === "tv" ? "TV Show" : "Movie");
  const rawDate =
    attachment.release_date || hydrated?.release_date || hydrated?.first_air_date || "";
  const year = attachment.release_year || (rawDate ? String(rawDate).slice(0, 4) : "");
  const hydratedGenre =
    Array.isArray(hydrated?.genres) && hydrated.genres.length > 0
      ? hydrated.genres[0]?.name || hydrated.genres[0]
      : "";
  const genreLabel =
    (Array.isArray(attachment.genres) && attachment.genres.length > 0 ? attachment.genres[0] : "") ||
    hydratedGenre;
  const metaParts = [year, genreLabel, type === "tv" ? "TV" : "Movie"].filter(Boolean);

  return (
    <Link to={detailPath} className="cm-chat-attachment cm-chat-attachment-media">
      {posterUrl && !imgFailed ? (
        <img
          src={posterUrl}
          alt={title}
          className="cm-chat-attachment-poster"
          width="44"
          height="66"
          loading="lazy"
          decoding="async"
          onError={() => setImgFailed(true)}
        />
      ) : (
        <div className="cm-chat-attachment-poster cm-chat-attachment-poster-fallback" aria-hidden="true">
          {type === "tv" ? "TV" : "Film"}
        </div>
      )}
      <div className="cm-chat-attachment-meta">
        <strong className="cm-chat-attachment-title">{title}</strong>
        <span className="cm-chat-attachment-sub">{metaParts.join(" · ")}</span>
      </div>
    </Link>
  );
}

function CompactAttachment({ attachment, resolvedGif, gifResolving = false }) {
  if (!attachment || typeof attachment !== "object") return null;
  const type = attachment.type || attachment.media_type;

  if (type === "movie" || type === "tv") {
    return <MediaAttachment attachment={attachment} type={type} />;
  }

  if (type === "gif") {
    return (
      <GifAttachment
        attachment={attachment}
        resolvedGif={resolvedGif}
        gifResolving={gifResolving}
      />
    );
  }

  if (type === "link") {
    return (
      <a
        href={attachment.url}
        target="_blank"
        rel="noopener noreferrer"
        className="cm-chat-attachment cm-chat-attachment-link"
      >
        <div className="cm-chat-attachment-meta">
          <strong className="cm-chat-attachment-title">{attachment.title || attachment.domain}</strong>
          <span className="cm-chat-attachment-sub">{attachment.domain || attachment.url}</span>
        </div>
      </a>
    );
  }

  return null;
}

export default memo(CompactAttachment);
