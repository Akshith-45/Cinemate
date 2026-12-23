import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";

const ToastContext = createContext(null);
const DEFAULT_DURATION_MS = 4000;

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const timersRef = useRef(new Map());
  const nextIdRef = useRef(1);
  const recentDedupeRef = useRef(new Map());

  const dismissToast = useCallback((id) => {
    const timer = timersRef.current.get(id);
    if (timer) {
      window.clearTimeout(timer);
      timersRef.current.delete(id);
    }
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const showToast = useCallback(
    ({ type = "info", message = "", durationMs = DEFAULT_DURATION_MS, dedupeKey = "" } = {}) => {
      const text = typeof message === "string" ? message.trim() : "";
      if (!text) return null;

      const effectiveKey = dedupeKey || `${type}:${text}`;
      const now = Date.now();
      const lastShownAt = recentDedupeRef.current.get(effectiveKey);
      if (lastShownAt && now - lastShownAt < 1500) {
        return null;
      }
      recentDedupeRef.current.set(effectiveKey, now);

      const id = `toast-${nextIdRef.current++}`;
      setToasts((prev) => {
        const filtered = dedupeKey ? prev.filter((item) => item.dedupeKey !== dedupeKey) : prev;
        return [...filtered.slice(-3), { id, type, message: text, dedupeKey }];
      });

      if (durationMs > 0) {
        const timer = window.setTimeout(() => {
          timersRef.current.delete(id);
          setToasts((prev) => prev.filter((item) => item.id !== id));
        }, durationMs);
        timersRef.current.set(id, timer);
      }

      return id;
    },
    []
  );

  const toastSuccess = useCallback(
    (message, options = {}) => showToast({ ...options, type: "success", message }),
    [showToast]
  );

  const toastError = useCallback(
    (message, options = {}) => showToast({ ...options, type: "error", message }),
    [showToast]
  );

  useEffect(() => {
    return () => {
      for (const timer of timersRef.current.values()) {
        window.clearTimeout(timer);
      }
      timersRef.current.clear();
    };
  }, []);

  const value = useMemo(
    () => ({
      toasts,
      showToast,
      toastSuccess,
      toastError,
      dismissToast,
    }),
    [toasts, showToast, toastSuccess, toastError, dismissToast]
  );

  return (
    <ToastContext.Provider value={value}>
      {children}
      {toasts.length > 0 && (
        <div className="cm-toast-region" role="region" aria-label="Notifications">
          {toasts.map((toast) => (
            <div
              key={toast.id}
              className={`cm-toast cm-toast--${toast.type}`}
              role={toast.type === "error" ? "alert" : "status"}
              aria-live={toast.type === "error" ? "assertive" : "polite"}
            >
              <span className="cm-toast-message">{toast.message}</span>
              <button
                type="button"
                className="cm-toast-close"
                aria-label="Dismiss notification"
                onClick={() => dismissToast(toast.id)}
              >
                &times;
              </button>
            </div>
          ))}
        </div>
      )}
    </ToastContext.Provider>
  );
}

export function useToast() {
  const ctx = useContext(ToastContext);
  if (!ctx) {
    throw new Error("useToast must be used inside ToastProvider.");
  }
  return ctx;
}

export function useOptionalToast() {
  return (
    useContext(ToastContext) || {
      toasts: [],
      showToast: () => null,
      toastSuccess: () => null,
      toastError: () => null,
      dismissToast: () => {},
    }
  );
}
