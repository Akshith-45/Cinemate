import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import MovieActivityControls from "./components/MovieActivityControls";
import ProfileActivitySection from "./components/ProfileActivitySection";

const authMocks = vi.hoisted(() => ({
  isAuthenticated: true,
}));

const activityMocks = vi.hoisted(() => ({
  fetchMediaActivity: vi.fn(),
  markMediaWatched: vi.fn(),
  removeMediaWatched: vi.fn(),
  rewatchMedia: vi.fn(),
  addToWatchlist: vi.fn(),
  removeFromWatchlist: vi.fn(),
  likeMedia: vi.fn(),
  unlikeMedia: vi.fn(),
  rateMedia: vi.fn(),
  removeMediaRating: vi.fn(),
  fetchUserProfileActivity: vi.fn(),
}));

vi.mock("./context/AuthContext", () => ({
  useOptionalAuth: () => ({ isAuthenticated: authMocks.isAuthenticated }),
}));

vi.mock("./api/activityApi", () => activityMocks);

describe("CineMate Movie Activity Frontend", () => {
  afterEach(() => {
    cleanup();
  });

  beforeEach(() => {
    vi.clearAllMocks();
    authMocks.isAuthenticated = true;
  });

  it("renders sign-in prompt when unauthenticated", () => {
    authMocks.isAuthenticated = false;
    render(
      <MemoryRouter>
        <MovieActivityControls tmdbId="27205" mediaType="movie" />
      </MemoryRouter>
    );
    expect(screen.getByTestId("activity-signin-prompt")).toBeTruthy();
  });

  it("handles watched, rewatch, watchlist, and like updates for TV and Movie without rating dropdown", async () => {
    activityMocks.fetchMediaActivity.mockResolvedValue({
      tmdb_id: 70523,
      media_type: "tv",
      watched: false,
      watch_count: 0,
      in_watchlist: false,
      liked: false,
      rating: null,
    });
    activityMocks.markMediaWatched.mockResolvedValue({
      tmdb_id: 70523,
      media_type: "tv",
      watched: true,
      watch_count: 1,
      in_watchlist: false,
      liked: false,
      rating: null,
    });
    activityMocks.rewatchMedia.mockResolvedValue({
      tmdb_id: 70523,
      media_type: "tv",
      watched: true,
      watch_count: 2,
      in_watchlist: false,
      liked: false,
      rating: null,
    });
    activityMocks.addToWatchlist.mockResolvedValue({
      tmdb_id: 70523,
      media_type: "tv",
      watched: true,
      watch_count: 2,
      in_watchlist: true,
      liked: false,
      rating: null,
    });
    activityMocks.likeMedia.mockResolvedValue({
      tmdb_id: 70523,
      media_type: "tv",
      watched: true,
      watch_count: 2,
      in_watchlist: true,
      liked: true,
      rating: null,
    });

    render(
      <MemoryRouter>
        <MovieActivityControls tmdbId="70523" mediaType="tv" />
      </MemoryRouter>
    );

    expect(screen.queryByLabelText("Your Rating")).toBeNull();

    const watchBtn = await screen.findByRole("button", { name: "Mark Watched" });
    await waitFor(() => {
      expect(watchBtn.disabled).toBe(false);
    });
    fireEvent.click(watchBtn);

    await waitFor(() => {
      expect(activityMocks.markMediaWatched).toHaveBeenCalledWith("70523", "tv");
    });
    expect(screen.getByRole("button", { name: "Watched" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "+ Rewatch" }));
    await waitFor(() => {
      expect(activityMocks.rewatchMedia).toHaveBeenCalledWith("70523", "tv");
    });
    expect(await screen.findByRole("button", { name: "Watched (2x)" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "+ Watchlist" }));
    await waitFor(() => {
      expect(activityMocks.addToWatchlist).toHaveBeenCalledWith("70523", "tv");
    });

    fireEvent.click(screen.getByRole("button", { name: "Like" }));
    await waitFor(() => {
      expect(activityMocks.likeMedia).toHaveBeenCalledWith("70523", "tv");
    });
    expect(screen.getByRole("button", { name: "Liked" })).toBeTruthy();
  });

  it("renders profile activity grid/list, filters, counts, and private state", async () => {
    const onCountsLoaded = vi.fn();
    activityMocks.fetchUserProfileActivity.mockResolvedValue({
      category: "watched",
      counts: { watched: 2, watchlist: 1, rewatched: 1, ratings: 1 },
      items: [
        {
          tmdb_id: 27205,
          media_type: "movie",
          watched: true,
          watch_count: 2,
          rating: 9.5,
          last_watched_at: "2026-12-15T10:00:00+00:00",
          movie_snapshot: { title: "Inception", release_year: 2010, poster_path: "/inc.jpg" },
        },
      ],
      pagination: { page: 1, total: 1, total_pages: 1, has_next: false, has_prev: false },
    });

    render(
      <MemoryRouter>
        <ProfileActivitySection userId="user-1" category="watched" onCountsLoaded={onCountsLoaded} />
      </MemoryRouter>
    );

    expect(await screen.findByText("Inception")).toBeTruthy();
    expect(onCountsLoaded).toHaveBeenCalledWith({ watched: 2, watchlist: 1, rewatched: 1, ratings: 1 });

    // Switch to List view
    fireEvent.click(screen.getByRole("button", { name: "List" }));
    expect(screen.getByText(/Watched \(2x\)/i)).toBeTruthy();

    // Private 403 handling
    activityMocks.fetchUserProfileActivity.mockRejectedValueOnce(
      Object.assign(new Error("Private"), { status: 403 })
    );
    fireEvent.click(screen.getByRole("tab", { name: "Movies" }));
    expect(await screen.findByText(/is private\./i)).toBeTruthy();
  });
});
