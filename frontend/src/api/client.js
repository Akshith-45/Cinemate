import { invalidateCache, runCachedGet } from "./requestCache";

const DEFAULT_API_BASE_URL = "http://localhost:5000/api";
const DEFAULT_TIMEOUT_MS = 15000;
const STATE_CHANGING_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || DEFAULT_API_BASE_URL
).replace(/\/+$/, "");

let memoryCsrfToken = "";

export function setCsrfToken(token) {
  memoryCsrfToken = token || "";
}

function readCookie(name) {
  const prefix = `${name}=`;
  const cookies = document.cookie ? document.cookie.split(";") : [];
  for (const part of cookies) {
    const trimmed = part.trim();
    if (trimmed.startsWith(prefix)) {
      return decodeURIComponent(trimmed.slice(prefix.length));
    }
  }
  return "";
}

export function getCsrfToken() {
  return readCookie("cm_csrf") || memoryCsrfToken;
}

export function invalidateApiCache(prefix = "") {
  invalidateCache(prefix);
}

function parseRetryAfterSeconds(headerValue, detailsObj) {
  if (headerValue) {
    const parsed = Number.parseFloat(String(headerValue).trim());
    if (Number.isFinite(parsed) && parsed > 0) {
      return Math.ceil(parsed);
    }
  }
  const detailVal = detailsObj?.retry_after_seconds;
  if (typeof detailVal === "number" && Number.isFinite(detailVal) && detailVal > 0) {
    return Math.ceil(detailVal);
  }
  return null;
}

export class ApiError extends Error {
  constructor(
    message,
    { status = 0, code = "NETWORK_ERROR", details = null, errors = null, retryAfter = null } = {}
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.errors = errors;
    this.retryAfter = retryAfter;
  }
}

async function parseJsonSafely(response) {
  const text = await response.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

async function executeFetch(path, options = {}) {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const url = `${API_BASE_URL}${normalizedPath}`;
  const method = (options.method || "GET").toUpperCase();
  const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
  const isFormData = options.body instanceof FormData;

  const headers = {
    Accept: "application/json",
    ...(options.headers || {}),
  };

  if (!isFormData && options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }

  if (STATE_CHANGING_METHODS.has(method)) {
    const csrf = getCsrfToken();
    if (csrf) {
      headers["X-CSRF-Token"] = csrf;
    }
  }

  const controller = new AbortController();
  const externalSignal = options.signal;
  const onExternalAbort = () => controller.abort();
  if (externalSignal) {
    if (externalSignal.aborted) {
      controller.abort();
    } else {
      externalSignal.addEventListener("abort", onExternalAbort, { once: true });
    }
  }
  const timerId = window.setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetch(url, {
      method,
      credentials: "include",
      headers,
      body:
        options.body === undefined
          ? undefined
          : isFormData
            ? options.body
            : JSON.stringify(options.body),
      signal: controller.signal,
    });

    const payload = await parseJsonSafely(response);

    if (!response.ok) {
      const errObj = payload?.error || {};
      const retryAfter =
        response.status === 429
          ? parseRetryAfterSeconds(response.headers?.get?.("Retry-After"), errObj.details)
          : null;
      const baseMessage =
        payload?.message || errObj.message || `Request failed with HTTP ${response.status}.`;
      const finalMessage =
        response.status === 429 && retryAfter && !baseMessage.includes(`${retryAfter}`)
          ? `${baseMessage} Try again in ${retryAfter}s.`
          : baseMessage;

      throw new ApiError(finalMessage, {
        status: response.status,
        code: errObj.code || (response.status === 429 ? "RATE_LIMIT_EXCEEDED" : "HTTP_ERROR"),
        details: errObj.details || null,
        errors: payload?.errors || null,
        retryAfter,
      });
    }

    if (payload?.data?.csrf_token) {
      setCsrfToken(payload.data.csrf_token);
    }

    return payload;
  } catch (error) {
    if (error instanceof ApiError) {
      throw error;
    }
    if (error.name === "AbortError") {
      if (externalSignal?.aborted) {
        throw new ApiError("Request was cancelled.", {
          code: "REQUEST_ABORTED",
        });
      }
      throw new ApiError("Request timed out while contacting the backend.", {
        code: "REQUEST_TIMEOUT",
      });
    }
    throw new ApiError(
      "Unable to reach the CineMate backend. Ensure Flask is running and CORS is configured.",
      { code: "NETWORK_ERROR" }
    );
  } finally {
    window.clearTimeout(timerId);
    if (externalSignal) {
      externalSignal.removeEventListener("abort", onExternalAbort);
    }
  }
}

export async function apiRequest(path, options = {}) {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const method = (options.method || "GET").toUpperCase();

  // Optional shared deduplication/caching for GET requests; mutations run directly
  if (method === "GET" && (options.dedupe || (options.cacheTtlMs ?? 0) > 0)) {
    const cacheKey = options.cacheKey || `GET:${normalizedPath}`;
    return runCachedGet(
      cacheKey,
      () => executeFetch(normalizedPath, { ...options, signal: undefined }),
      {
        ttlMs: options.cacheTtlMs ?? 0,
        staleTtlMs: options.staleTtlMs ?? 0,
        persist: Boolean(options.persist),
        forceRefresh: Boolean(options.forceRefresh),
        signal: options.signal,
        cooldownMs: options.cooldownMs,
        onRevalidate: options.onRevalidate,
      }
    );
  }

  return executeFetch(normalizedPath, options);
}
