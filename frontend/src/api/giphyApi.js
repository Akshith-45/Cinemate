const GIPHY_API_BASE = "https://api.giphy.com/v1/gifs";

function getGiphyApiKey() {
  return String(import.meta.env.VITE_GIPHY_API_KEY || "").trim();
}

export function isGiphyConfigured() {
  return Boolean(getGiphyApiKey());
}

function mapGiphyItem(row) {
  if (!row || typeof row !== "object") return null;
  const images = row.images || {};
  const full = images.fixed_height || images.original || {};
  const preview = images.fixed_height_small || images.fixed_width_small || full;
  const url = typeof full.url === "string" ? full.url.trim() : "";
  const previewUrl = typeof preview.url === "string" ? preview.url.trim() : url;
  const id = String(row.id || "").trim();
  if (!id || (!url && !previewUrl)) return null;

  const width = Number.parseInt(full.width, 10);
  const height = Number.parseInt(full.height, 10);

  return {
    type: "gif",
    provider: "giphy",
    provider_id: id,
    url: url || previewUrl,
    preview_url: previewUrl || url,
    title: String(row.title || "").trim().slice(0, 120),
    width: Number.isFinite(width) && width > 0 ? width : null,
    height: Number.isFinite(height) && height > 0 ? height : null,
  };
}

async function requestGiphy(url, { signal } = {}) {
  let response;
  try {
    response = await fetch(url, {
      method: "GET",
      cache: "no-store",
      signal,
    });
  } catch (err) {
    if (err?.name === "AbortError") throw err;
    throw new Error("Unable to reach GIPHY right now. Please try again.");
  }

  if (response.status === 401 || response.status === 403) {
    throw new Error("GIPHY API key is invalid or unauthorized.");
  }
  if (response.status === 429) {
    throw new Error("GIPHY rate limit reached. Please wait a moment and try again.");
  }
  if (!response.ok) {
    throw new Error("GIPHY is temporarily unavailable.");
  }

  return response.json();
}

export async function searchGiphyGifs({ query = "", limit = 12 } = {}, { signal } = {}) {
  const apiKey = getGiphyApiKey();
  if (!apiKey) {
    return {
      configured: false,
      provider: "giphy",
      items: [],
      message: "GIPHY search requires VITE_GIPHY_API_KEY.",
    };
  }

  const cleanQ = String(query || "").trim().slice(0, 80);
  if (!cleanQ) {
    return fetchTrendingGiphyGifs({ limit }, { signal });
  }

  const safeLimit = Math.max(1, Math.min(Number(limit) || 12, 25));
  const params = new URLSearchParams({
    api_key: apiKey,
    q: cleanQ,
    limit: String(safeLimit),
    rating: "pg-13",
  });

  const payload = await requestGiphy(`${GIPHY_API_BASE}/search?${params.toString()}`, { signal });
  const items = Array.isArray(payload?.data) ? payload.data.map(mapGiphyItem).filter(Boolean) : [];
  return { configured: true, provider: "giphy", items };
}

export async function fetchTrendingGiphyGifs({ limit = 12 } = {}, { signal } = {}) {
  const apiKey = getGiphyApiKey();
  if (!apiKey) {
    return {
      configured: false,
      provider: "giphy",
      items: [],
      message: "GIPHY search requires VITE_GIPHY_API_KEY.",
    };
  }

  const safeLimit = Math.max(1, Math.min(Number(limit) || 12, 25));
  const params = new URLSearchParams({
    api_key: apiKey,
    limit: String(safeLimit),
    rating: "pg-13",
  });

  const payload = await requestGiphy(`${GIPHY_API_BASE}/trending?${params.toString()}`, { signal });
  const items = Array.isArray(payload?.data) ? payload.data.map(mapGiphyItem).filter(Boolean) : [];
  return { configured: true, provider: "giphy", items };
}

export async function fetchGiphyGifById(gifId, { signal } = {}) {
  const apiKey = getGiphyApiKey();
  const cleanId = String(gifId || "").trim();
  if (!apiKey || !cleanId) {
    return null;
  }

  const params = new URLSearchParams({ api_key: apiKey });
  const payload = await requestGiphy(
    `${GIPHY_API_BASE}/${encodeURIComponent(cleanId)}?${params.toString()}`,
    { signal }
  );
  return mapGiphyItem(payload?.data);
}

const GIPHY_BATCH_SIZE = 50;

export async function fetchGiphyGifsByIds(ids = [], { signal } = {}) {
  const uniqueIds = Array.from(
    new Set(
      (Array.isArray(ids) ? ids : [])
        .map((id) => String(id || "").trim())
        .filter(Boolean)
    )
  );

  const apiKey = getGiphyApiKey();
  if (!apiKey || uniqueIds.length === 0) {
    return {
      configured: Boolean(apiKey),
      itemsById: {},
      failedIds: [],
    };
  }

  const itemsById = {};
  const failedIds = [];

  for (let i = 0; i < uniqueIds.length; i += GIPHY_BATCH_SIZE) {
    const chunk = uniqueIds.slice(i, i + GIPHY_BATCH_SIZE);
    const params = new URLSearchParams({
      api_key: apiKey,
      ids: chunk.join(","),
    });

    try {
      const payload = await requestGiphy(`${GIPHY_API_BASE}?${params.toString()}`, { signal });
      const rows = Array.isArray(payload?.data) ? payload.data : [];
      for (const row of rows) {
        const mapped = mapGiphyItem(row);
        if (mapped) {
          itemsById[mapped.provider_id] = mapped;
        }
      }
      for (const id of chunk) {
        if (!itemsById[id]) {
          failedIds.push(id);
        }
      }
    } catch (err) {
      if (err?.name === "AbortError") throw err;
      failedIds.push(...chunk);
    }
  }

  return {
    configured: true,
    itemsById,
    failedIds,
  };
}
