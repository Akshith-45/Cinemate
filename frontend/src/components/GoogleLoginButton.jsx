import { useEffect, useRef, useState } from "react";
import { initGoogleOAuth, loginWithGoogle } from "../api/authApi";

const GIS_SCRIPT_SRC = "https://accounts.google.com/gsi/client";

function loadGisScript() {
  return new Promise((resolve, reject) => {
    if (window.google?.accounts?.id) {
      resolve();
      return;
    }

    const existing = document.querySelector(`script[src="${GIS_SCRIPT_SRC}"]`);
    if (existing) {
      if (existing.dataset.gisLoaded === "true") {
        resolve();
        return;
      }
      if (existing.dataset.gisError === "true") {
        reject(new Error("Failed to load Google Sign-In script."));
        return;
      }
      existing.addEventListener("load", () => resolve(), { once: true });
      existing.addEventListener(
        "error",
        () => reject(new Error("Failed to load Google Sign-In script.")),
        { once: true }
      );
      return;
    }

    const script = document.createElement("script");
    script.src = GIS_SCRIPT_SRC;
    script.async = true;
    script.defer = true;
    script.onload = () => {
      script.dataset.gisLoaded = "true";
      resolve();
    };
    script.onerror = () => {
      script.dataset.gisError = "true";
      reject(new Error("Failed to load Google Sign-In script."));
    };
    document.head.appendChild(script);
  });
}

export default function GoogleLoginButton({ onSuccess, onError, disabled = false }) {
  const buttonRef = useRef(null);
  const onSuccessRef = useRef(onSuccess);
  const onErrorRef = useRef(onError);
  const initializedKeyRef = useRef("");
  const submittingRef = useRef(false);

  const [initializing, setInitializing] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [configured, setConfigured] = useState(false);
  const [gisReady, setGisReady] = useState(false);
  const [challenge, setChallenge] = useState(null);
  const [challengeVersion, setChallengeVersion] = useState(0);
  const [initError, setInitError] = useState("");

  useEffect(() => {
    onSuccessRef.current = onSuccess;
    onErrorRef.current = onError;
  }, [onSuccess, onError]);

  useEffect(() => {
    let active = true;

    async function prepareGoogleOAuth() {
      setInitializing(true);
      setGisReady(false);
      setInitError("");

      try {
        const response = await initGoogleOAuth();
        if (!active) return;

        const {
          state,
          nonce,
          google_client_id: clientId,
          configured: isConfigured,
        } = response.data || {};

        if (!isConfigured || !clientId) {
          setConfigured(false);
          setChallenge(null);
          return;
        }

        setConfigured(true);
        setChallenge({ state, nonce, clientId });

        await loadGisScript();
        if (!active) return;

        if (!window.google?.accounts?.id) {
          throw new Error("Google Identity Services failed to initialize.");
        }

        setGisReady(true);
      } catch (err) {
        if (active) {
          setInitError(err.message || "Could not initialize Google Sign-In.");
        }
      } finally {
        if (active) {
          setInitializing(false);
        }
      }
    }

    prepareGoogleOAuth();
    return () => {
      active = false;
    };
  }, [challengeVersion]);

  useEffect(() => {
    if (
      initializing ||
      !configured ||
      !gisReady ||
      !challenge ||
      !buttonRef.current ||
      !window.google?.accounts?.id
    ) {
      return undefined;
    }

    const container = buttonRef.current;
    const renderKey = `${challenge.clientId}:${challenge.state}`;
    if (initializedKeyRef.current === renderKey && container.childElementCount > 0) {
      return undefined;
    }

    let active = true;
    try {
      window.google.accounts.id.initialize({
        client_id: challenge.clientId,
        nonce: challenge.nonce,
        use_fedcm_for_button: true,
        callback: async (credentialResponse) => {
          if (!active || submittingRef.current) return;

          if (!credentialResponse?.credential) {
            try {
              await loginWithGoogle({
                state: challenge.state,
                cancelled: true,
              });
            } catch {
              // Ignore cleanup failure on cancellation
            }
            onErrorRef.current?.("Google sign-in was cancelled.");
            setChallengeVersion((v) => v + 1);
            return;
          }

          submittingRef.current = true;
          setSubmitting(true);
          try {
            const authResult = await loginWithGoogle({
              id_token: credentialResponse.credential,
              state: challenge.state,
            });
            if (active) {
              onSuccessRef.current?.(authResult.data);
            }
          } catch (err) {
            if (active) {
              onErrorRef.current?.(err.message || "Google authentication failed.");
              setChallengeVersion((v) => v + 1);
            }
          } finally {
            submittingRef.current = false;
            if (active) {
              setSubmitting(false);
            }
          }
        },
      });

      container.innerHTML = "";
      window.google.accounts.id.renderButton(container, {
        theme: "filled_black",
        size: "large",
        text: "continue_with",
        shape: "rectangular",
        width: 280,
      });
      initializedKeyRef.current = renderKey;
    } catch (err) {
      setInitError(err.message || "Failed to render Google Sign-In button.");
    }

    return () => {
      active = false;
      initializedKeyRef.current = "";
      container.innerHTML = "";
    };
  }, [initializing, configured, gisReady, challenge]);

  if (initializing) {
    return <p className="muted">Preparing Google Sign-In...</p>;
  }

  if (initError) {
    return (
      <div className="alert alert-error" role="alert">
        {initError}
      </div>
    );
  }

  if (!configured) {
    return (
      <div className="alert alert-warn">
        Google OAuth is not configured yet. Set <code>GOOGLE_CLIENT_ID</code> in{" "}
        <code>backend/.env</code> to enable Google Sign-In.
      </div>
    );
  }

  return (
    <div className="stack-sm" style={{ alignItems: "center", width: "100%" }}>
      <div className="cm-google-btn-wrap">
        <div
          ref={buttonRef}
          data-testid="google-signin-button"
          className={`cm-google-btn-slot ${disabled || submitting ? "is-disabled" : ""}`}
          aria-label="Continue with Google"
          aria-disabled={disabled || submitting}
          aria-busy={submitting}
        />
      </div>
      {submitting && <p className="muted" style={{ textAlign: "center" }}>Verifying Google credentials...</p>}
    </div>
  );
}
