import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import AchievementsPage from "./pages/AchievementsPage";

const mocks = vi.hoisted(() => ({
  fetchMyAchievements: vi.fn(),
  reconcileMyAchievements: vi.fn(),
  fetchMonthlyChallenges: vi.fn(),
  joinMonthlyChallenge: vi.fn(),
  fetchLeaderboard: vi.fn(),
}));

vi.mock("./api/achievementApi", () => ({
  fetchMyAchievements: mocks.fetchMyAchievements,
  reconcileMyAchievements: mocks.reconcileMyAchievements,
  fetchMonthlyChallenges: mocks.fetchMonthlyChallenges,
  joinMonthlyChallenge: mocks.joinMonthlyChallenge,
  fetchLeaderboard: mocks.fetchLeaderboard,
}));

describe("Phase 5.2 Achievements, Challenges & Leaderboards", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("renders achievements, joins monthly challenge, and displays friend leaderboard", async () => {
    mocks.fetchMyAchievements.mockResolvedValue({
      summary: {
        total_points: 15,
        unlocked_count: 1,
        total_count: 2,
        completion_percentage: 50,
        recently_unlocked: [
          {
            achievement_id: "first_watch",
            name: "First Watch",
            description: "Log your first movie.",
            category: "watching",
            tier: "bronze",
            points: 15,
            icon: "🎬",
            unlocked: true,
          },
        ],
      },
      items: [
        {
          achievement_id: "first_watch",
          name: "First Watch",
          description: "Log your first movie.",
          category: "watching",
          tier: "bronze",
          points: 15,
          icon: "🎬",
          progress: 1,
          target: 1,
          unlocked: true,
        },
        {
          achievement_id: "cinephile_10",
          name: "Cinephile",
          description: "Watch 10 unique movies.",
          category: "watching",
          tier: "silver",
          points: 40,
          icon: "🍿",
          progress: 3,
          target: 10,
          unlocked: false,
        },
      ],
    });
    mocks.fetchMonthlyChallenges.mockResolvedValue({
      period_key: "2026-12",
      active_challenges: [
        {
          challenge_id: "monthly_genre_thriller",
          title: "Suspense & Shadows",
          description: "Watch 3 Thriller titles.",
          target: 3,
          reward_points: 60,
          joined: false,
          progress: 0,
          completed: false,
        },
      ],
      completed_history: [],
    });
    mocks.joinMonthlyChallenge.mockResolvedValue({
      challenge: { challenge_id: "monthly_genre_thriller", joined: true },
    });
    mocks.fetchLeaderboard.mockResolvedValue({
      items: [
        { rank: 1, is_self: false, score: 50, user: { id: "u2", username: "diya", display_name: "Diya" } },
        { rank: 2, is_self: true, score: 15, user: { id: "u1", username: "aarav", display_name: "Aarav" } },
      ],
    });

    render(
      <MemoryRouter>
        <AchievementsPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("50%")).toBeTruthy();
    expect(screen.getAllByText("First Watch").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("3 / 10")).toBeTruthy();
    expect(screen.getByText("@diya")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Join Challenge" }));
    await waitFor(() => {
      expect(mocks.joinMonthlyChallenge).toHaveBeenCalledWith("monthly_genre_thriller");
    });
  });

  it("renders retryable error state when achievements fail to load", async () => {
    mocks.fetchMyAchievements.mockRejectedValue(new Error("Achievements unavailable"));
    mocks.fetchMonthlyChallenges.mockResolvedValue({ active_challenges: [], completed_history: [] });
    mocks.fetchLeaderboard.mockResolvedValue({ items: [] });

    render(
      <MemoryRouter>
        <AchievementsPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("Achievements unavailable")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Retry" })).toBeTruthy();
  });
});
