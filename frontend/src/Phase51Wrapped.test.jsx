import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import WrappedPage from "./pages/WrappedPage";

const mocks = vi.hoisted(() => ({
  fetchWrapped: vi.fn(),
}));

vi.mock("./context/AuthContext", () => ({
  useAuth: () => ({
    isAuthenticated: true,
    user: { id: "u1", username: "aarav", display_name: "Aarav" },
  }),
}));

vi.mock("./api/wrappedApi", () => ({
  fetchWrapped: mocks.fetchWrapped,
}));

describe("Phase 5.1 CineMate Wrapped", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("renders empty state when user has insufficient activity in period", async () => {
    mocks.fetchWrapped.mockResolvedValue({
      wrapped: {
        period: { type: "year", label: "2026 Wrapped", start_date: "2026-01-01", end_date: "2026-12-31" },
        insufficient_data: true,
        viewing_stats: { unique_movies_watched: 0, unique_tv_watched: 0 },
      },
    });

    render(
      <MemoryRouter>
        <WrappedPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("No Completed Watches in This Period")).toBeTruthy();
  });

  it("walks through story chapters and renders ShareableWrappedCard with privacy toggles", async () => {
    mocks.fetchWrapped.mockResolvedValue({
      wrapped: {
        period: { type: "year", label: "2026 Wrapped", start_date: "2026-01-01", end_date: "2026-12-31" },
        insufficient_data: false,
        viewing_stats: {
          unique_movies_watched: 10,
          unique_tv_watched: 3,
          total_unique_titles: 13,
          total_watch_events: 15,
          total_rewatches: 2,
          longest_streak_days: 5,
          most_active_month: { month: "December", watch_events: 6 },
          most_active_day_of_week: { day: "Saturday", watch_events: 5 },
        },
        preferences: {
          top_genres: [{ name: "Science Fiction", count: 6 }],
          top_genre_combinations: [{ combination: "Science Fiction + Thriller", count: 3 }],
          favourite_directors: [{ name: "Christopher Nolan", count: 3 }],
          favourite_actors: [{ name: "Cillian Murphy", count: 3 }],
          top_languages: [{ language: "EN", count: 11 }],
          favourite_decades: [{ decade: "2010s", count: 5 }],
        },
        behaviour: {
          reviews_count: 4,
          most_frequent_verdict: { name: "Masterpiece", count: 2 },
          verdict_distribution: [{ name: "Masterpiece", count: 2 }],
          most_revisited: { tmdb_id: 27205, media_type: "movie", title: "Inception", rewatches: 2 },
        },
        personality: {
          title: "The Plot-Twist Detective",
          punchline: "Sleep is temporary.",
          allegations: ["Rewatches Inception yearly."],
        },
        evolution: {
          insufficient_data: false,
          summary: "Science Fiction share increased from 20% to 46%.",
          shifts: [{ description: "Science Fiction share increased from 20% to 46%." }],
        },
        featured_posters: [],
      },
    });

    render(
      <MemoryRouter>
        <WrappedPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("2026 Wrapped")).toBeTruthy();

    // Advance through chapters to Chapter 10 (ShareableWrappedCard)
    for (let i = 0; i < 9; i++) {
      fireEvent.click(screen.getByRole("button", { name: /Next/i }));
    }

    const card = await screen.findByTestId("shareable-wrapped-card");
    expect(card.textContent).toContain("@aarav");
    expect(card.textContent).toContain("The Plot-Twist Detective");

    // Toggle off handle visibility
    fireEvent.click(screen.getByLabelText(/Include @aarav/i));
    expect(card.textContent).not.toContain("@aarav");
  });
});
