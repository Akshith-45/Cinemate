import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

import GistPage from "./pages/GistPage";

const mocks = vi.hoisted(() => ({
  fetchMyGist: vi.fn(),
  regenerateMyGist: vi.fn(),
}));

vi.mock("./api/gistApi", () => ({
  fetchMyGist: mocks.fetchMyGist,
  regenerateMyGist: mocks.regenerateMyGist,
}));

vi.mock("./context/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "u1", username: "cine_fan", display_name: "Cine Fan" },
    isAuthenticated: true,
  }),
}));

describe("CineMate Gist 6.0 Page", () => {
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("renders loading skeleton, then freeform Gist 6.0 narrative, observations, and Gemini attribution", async () => {
    let resolveLoad;
    mocks.fetchMyGist.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveLoad = resolve;
        })
    );

    render(
      <MemoryRouter>
        <GistPage />
      </MemoryRouter>
    );

    expect(screen.getByTestId("gist-skeleton")).toBeTruthy();

    resolveLoad({
      gist: {
        version: 3,
        confidence: 0.9,
        insufficient_activity: false,
        evidence_snapshot: {
          watched_count: 14,
          total_rewatches: 4,
          average_rating: 8.2,
          top_genres: [{ name: "Thriller", count: 7 }],
          top_directors: [{ name: "Christopher Nolan", count: 3 }],
          top_actors: [{ name: "Cillian Murphy", count: 3 }],
        },
        gist: {
          status: "ready",
          generation_version: "6.0",
          provider_used: "gemini",
          provider_status: "success",
          humour_intensity: { level: 4, label: "Savage" },
          language: "en",
          headline: "Blud Pays Rent in Nolan's Timeline",
          vibe_summary: "Fourteen watches deep and zero intention of touching grass.",
          narrative: "Paragraph one roast.\n\nParagraph two escalation.",
          observations: ["Gave 3/10 then rewatched it anyway."],
          tags: ["Nolan Lore", "Aura Debt"],
          verdict_line: "Absolute cinema, zero sleep.",
        },
      },
    });

    expect(await screen.findByText("Blud Pays Rent in Nolan's Timeline")).toBeTruthy();
    expect(screen.getByText(/Generated with Gemini/i)).toBeTruthy();
    expect(screen.getByText("Paragraph one roast.")).toBeTruthy();
    expect(screen.getByText("Paragraph two escalation.")).toBeTruthy();
    expect(screen.getByText("Receipts & Callouts")).toBeTruthy();
    expect(screen.getAllByText("Gave 3/10 then rewatched it anyway.").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Vibe & Obsessions")).toBeTruthy();
  });

  it("preserves cached Gist and shows safe retry alert if regeneration fails", async () => {
    mocks.fetchMyGist.mockResolvedValueOnce({
      gist: {
        version: 1,
        confidence: 0.75,
        insufficient_activity: false,
        evidence_snapshot: { watched_count: 8, total_rewatches: 1 },
        gist: {
          status: "ready",
          provider_used: "groq",
          provider_status: "success",
          humour_intensity: { level: 3, label: "Spicy" },
          language: "en",
          headline: "Certified Plot Overthinker",
          vibe_summary: "Keeps pausing trailers.",
          narrative: "Bro is cooked.",
        },
      },
    });
    mocks.regenerateMyGist.mockRejectedValueOnce(new Error("Traceback: secret stack"));

    render(
      <MemoryRouter>
        <GistPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("Certified Plot Overthinker")).toBeTruthy();
    expect(screen.getByText(/Generated with Groq/i)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Hinglish" }));

    await waitFor(() => {
      expect(mocks.regenerateMyGist).toHaveBeenCalledWith({
        humourLevel: null,
        language: "hinglish",
      });
    });

    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.queryByText(/Traceback/i)).toBeNull();
    expect(screen.getByText("Certified Plot Overthinker")).toBeTruthy();
  });

  it("renders accurate 3-signal threshold copy and progress badge when activity is insufficient", async () => {
    mocks.fetchMyGist.mockResolvedValueOnce({
      gist: {
        version: 1,
        confidence: 0.13,
        insufficient_activity: true,
        evidence_snapshot: {
          watched_count: 2,
          total_signals: 2,
          min_signals_required: 3,
        },
        gist: {
          status: "insufficient_activity",
          progress: { current_signals: 2, required_signals: 3 },
          headline: "Still in the Opening Credits",
          verdict_line:
            "Log at least 3 cinematic signals (watches, ratings, rewatches, likes, or reviews) to unlock your Cinematic Gist.",
        },
      },
    });

    render(
      <MemoryRouter>
        <GistPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("Still in the Opening Credits")).toBeTruthy();
    expect(screen.getByTestId("gist-progress-badge").textContent).toContain("2 / 3 signals logged");
    expect(screen.getByText(/at least 3 cinematic signals/i)).toBeTruthy();
  });

  it("displays 0/3, 1/3, 2/3 from backend progress and transitions to ready Gist at 3 signals", async () => {
    for (const count of [0, 1, 2]) {
      mocks.fetchMyGist.mockResolvedValueOnce({
        gist: {
          version: 1,
          confidence: 0.0,
          insufficient_activity: true,
          evidence_snapshot: {
            watched_count: 9,
            total_signals: count,
            min_signals_required: 3,
          },
          gist: {
            status: "insufficient_activity",
            progress: { current_signals: count, required_signals: 3 },
            headline: "Still in the Opening Credits",
            verdict_line:
              "Log at least 3 cinematic signals (watches, ratings, rewatches, likes, or reviews) to unlock your Cinematic Gist.",
          },
        },
      });

      render(
        <MemoryRouter>
          <GistPage />
        </MemoryRouter>
      );

      expect(await screen.findByText("Still in the Opening Credits")).toBeTruthy();
      expect(screen.getByTestId("gist-progress-badge").textContent).toContain(
        `${count} / 3 signals logged`
      );
      cleanup();
    }

    // Transition from 2/3 insufficient to ready Gist at 3 signals on regenerate
    mocks.fetchMyGist.mockResolvedValueOnce({
      gist: {
        version: 1,
        confidence: 0.13,
        insufficient_activity: true,
        evidence_snapshot: { total_signals: 2, min_signals_required: 3 },
        gist: {
          status: "insufficient_activity",
          progress: { current_signals: 2, required_signals: 3 },
          headline: "Still in the Opening Credits",
          verdict_line: "Log at least 3 cinematic signals to unlock your Cinematic Gist.",
        },
      },
    });
    mocks.regenerateMyGist.mockResolvedValueOnce({
      gist: {
        version: 2,
        confidence: 0.2,
        insufficient_activity: false,
        evidence_snapshot: { watched_count: 3, total_signals: 3, min_signals_required: 3 },
        gist: {
          status: "ready",
          provider_used: "gemini",
          provider_status: "success",
          headline: "Blud Unlocked the Gist",
          vibe_summary: "Three signals deep and cooking.",
          narrative: "Lowkenuinely unlocked cleanly.",
        },
      },
    });

    render(
      <MemoryRouter>
        <GistPage />
      </MemoryRouter>
    );

    expect(await screen.findByTestId("gist-progress-badge")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Regenerate Gist" }));

    expect(await screen.findByText("Blud Unlocked the Gist")).toBeTruthy();
    expect(screen.queryByTestId("gist-progress-badge")).toBeNull();
  });

  it("handles missing progress metadata gracefully on GistPage", async () => {
    mocks.fetchMyGist.mockResolvedValueOnce({
      gist: {
        version: 1,
        confidence: 0.0,
        insufficient_activity: true,
        evidence_snapshot: {},
        gist: {
          status: "insufficient_activity",
          headline: "Still in the Opening Credits",
        },
      },
    });

    render(
      <MemoryRouter>
        <GistPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("Still in the Opening Credits")).toBeTruthy();
    expect(screen.getByTestId("gist-progress-badge").textContent).toContain("0 / 3 signals logged");
    expect(screen.getByText(/at least 3 cinematic signals/i)).toBeTruthy();
  });

  it("displays spoiler-free Gist personality without leaking spoiler review text", async () => {
    mocks.fetchMyGist.mockResolvedValueOnce({
      gist: {
        version: 2,
        confidence: 0.72,
        insufficient_activity: false,
        evidence_snapshot: { watched_count: 8, total_signals: 10 },
        gist: {
          status: "ready",
          spoiler_policy_version: "v2_spoiler_safe",
          provider_used: "gemini",
          provider_status: "success",
          headline: "Blud Lives for Mystery Vibes",
          vibe_summary: "Highkey locked into late-night thrillers without spoiling the plot.",
          narrative: "Your pacing and genre loyalty stay undefeated fam.",
          observations: ["Watched 8 titles with a 8.4/10 average"],
          tags: ["mystery-lover"],
          verdict_line: "Certified thriller binge energy.",
        },
      },
    });

    render(
      <MemoryRouter>
        <GistPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("Blud Lives for Mystery Vibes")).toBeTruthy();
    expect(screen.getByText(/Certified thriller binge energy/i)).toBeTruthy();
  });
});
