import { useEffect, useRef, useState } from "react";
import { apiRequest } from "../api/client";
import {
  getOpeningSoundMuted,
  playOpeningSound,
  setOpeningSoundMuted,
} from "../utils/openingSound";

let sessionSoundAttempted = false;

export function resetOpeningSoundSessionForTests() {
  sessionSoundAttempted = false;
}

export default function OpeningSoundController() {
  const [config, setConfig] = useState(null);
  const [muted, setMuted] = useState(() => getOpeningSoundMuted());
  const cleanupInteractionRef = useRef(null);

  useEffect(() => {
    const controller = new AbortController();
    apiRequest("/health/opening-sound", { signal: controller.signal, cacheTtlMs: 0 })
      .then((res) => {
        if (controller.signal.aborted) return;
        const soundConfig = res?.data?.opening_sound || null;
        setConfig(soundConfig);
      })
      .catch(() => {
        // Opening sound is non-critical; fail silently
      });

    return () => {
      controller.abort();
    };
  }, []);

  useEffect(() => {
    if (!config || !config.enabled || muted || sessionSoundAttempted) {
      return undefined;
    }

    sessionSoundAttempted = true;
    let active = true;

    playOpeningSound(config).then((result) => {
      if (!active || !result?.blocked) return;

      const handleFirstInteraction = () => {
        if (getOpeningSoundMuted()) return;
        playOpeningSound(config).catch(() => {});
      };

      const events = ["pointerdown", "keydown"];
      events.forEach((evt) => {
        window.addEventListener(evt, handleFirstInteraction, { once: true });
      });
      cleanupInteractionRef.current = () => {
        events.forEach((evt) => {
          window.removeEventListener(evt, handleFirstInteraction);
        });
      };
    });

    return () => {
      active = false;
      if (cleanupInteractionRef.current) {
        cleanupInteractionRef.current();
        cleanupInteractionRef.current = null;
      }
    };
  }, [config, muted]);

  if (!config?.enabled) {
    return null;
  }

  function handleToggleMute() {
    const nextMuted = !muted;
    setMuted(nextMuted);
    setOpeningSoundMuted(nextMuted);
    if (nextMuted && cleanupInteractionRef.current) {
      cleanupInteractionRef.current();
      cleanupInteractionRef.current = null;
    }
  }

  return (
    <button
      type="button"
      className="button button-secondary button-sm cm-opening-sound-toggle"
      onClick={handleToggleMute}
      aria-pressed={muted}
      aria-label={muted ? "Unmute opening sound" : "Mute opening sound"}
      title={muted ? "Opening sound muted (click to unmute)" : "Opening sound active (click to mute)"}
    >
      {muted ? "Sound: Muted" : "Sound: On"}
    </button>
  );
}
