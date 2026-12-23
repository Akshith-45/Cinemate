export const OPENING_SOUND_MUTE_STORAGE_KEY = "cinemate_opening_sound_muted";

export const OPENING_SOUND_PRESETS = [
  { id: "cinematic_chime", label: "Cinematic Chime" },
  { id: "theater_curtain", label: "Theater Curtain" },
  { id: "projector_click", label: "Projector Click" },
  { id: "soft_chord", label: "Soft Chord" },
];

export function getOpeningSoundMuted() {
  try {
    return window.localStorage.getItem(OPENING_SOUND_MUTE_STORAGE_KEY) === "true";
  } catch {
    return false;
  }
}

export function setOpeningSoundMuted(muted) {
  try {
    window.localStorage.setItem(OPENING_SOUND_MUTE_STORAGE_KEY, muted ? "true" : "false");
  } catch {
    // Ignore storage errors in restricted environments
  }
}

function normalizeVolume(rawVolume) {
  const parsed = Number(rawVolume);
  if (!Number.isFinite(parsed)) return 0.65;
  return Math.min(1, Math.max(0, Math.round(parsed * 100) / 100));
}

function playPresetWithWebAudio(presetId, volume = 0.65) {
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (!AudioCtx) {
    return { played: false, blocked: false };
  }

  let ctx;
  try {
    ctx = new AudioCtx();
    if (ctx.state === "suspended" && typeof ctx.resume === "function") {
      ctx.resume().catch(() => {});
    }
    if (ctx.state === "suspended") {
      try {
        ctx.close?.();
      } catch {
        // Ignore close error
      }
      return { played: false, blocked: true };
    }

    const effectiveVolume = normalizeVolume(volume);
    const now = ctx.currentTime;
    const master = ctx.createGain();
    master.gain.setValueAtTime(0.001, now);
    master.gain.exponentialRampToValueAtTime(Math.max(0.002, 0.22 * effectiveVolume), now + 0.04);
    master.gain.exponentialRampToValueAtTime(0.0008, now + 0.9);
    master.connect(ctx.destination);

    const patterns = {
      cinematic_chime: [
        { freq: 523.25, start: 0, dur: 0.45, type: "sine" },
        { freq: 659.25, start: 0.08, dur: 0.45, type: "sine" },
        { freq: 783.99, start: 0.16, dur: 0.55, type: "triangle" },
      ],
      theater_curtain: [
        { freq: 220, start: 0, dur: 0.65, type: "triangle" },
        { freq: 329.63, start: 0.12, dur: 0.65, type: "sine" },
        { freq: 440, start: 0.24, dur: 0.6, type: "sine" },
      ],
      projector_click: [
        { freq: 920, start: 0, dur: 0.06, type: "square" },
        { freq: 740, start: 0.08, dur: 0.06, type: "square" },
        { freq: 587.33, start: 0.16, dur: 0.25, type: "triangle" },
      ],
      soft_chord: [
        { freq: 392.0, start: 0, dur: 0.7, type: "sine" },
        { freq: 493.88, start: 0.03, dur: 0.7, type: "sine" },
        { freq: 587.33, start: 0.06, dur: 0.7, type: "sine" },
      ],
    };

    const notes = patterns[presetId] || patterns.cinematic_chime;
    notes.forEach(({ freq, start, dur, type }) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freq, now + start);
      gain.gain.setValueAtTime(0.001, now + start);
      gain.gain.exponentialRampToValueAtTime(0.35, now + start + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.001, now + start + dur);
      osc.connect(gain);
      gain.connect(master);
      osc.start(now + start);
      osc.stop(now + start + dur + 0.02);
    });

    window.setTimeout(() => {
      try {
        ctx.close?.();
      } catch {
        // Ignore close error
      }
    }, 1100);

    return { played: true, blocked: false };
  } catch {
    try {
      ctx?.close?.();
    } catch {
      // Ignore
    }
    return { played: false, blocked: false };
  }
}

export async function playOpeningSound(config = {}) {
  const customUrl = String(config?.custom_audio_url || "").trim();
  const presetId = String(config?.preset || "cinematic_chime").trim();
  const volume = normalizeVolume(config?.volume);

  if (presetId === "custom" && customUrl && typeof Audio !== "undefined") {
    try {
      const audio = new Audio(customUrl);
      audio.volume = volume;
      const playPromise = audio.play();
      if (playPromise && typeof playPromise.then === "function") {
        await playPromise;
      }
      return { played: true, blocked: false };
    } catch (err) {
      if (err?.name === "NotAllowedError") {
        return { played: false, blocked: true };
      }
      // Fall back to preset if custom URL fails to decode or load
    }
  }

  return playPresetWithWebAudio(presetId === "custom" ? "cinematic_chime" : presetId, volume);
}
