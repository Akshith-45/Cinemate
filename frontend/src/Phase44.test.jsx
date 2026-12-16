import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import FeedPage from "./pages/FeedPage";
import GenreDiscoveryPage from "./pages/GenreDiscoveryPage";
import GistPage from "./pages/GistPage";
import NotificationsPage from "./pages/NotificationsPage";
import PersonDetailPage from "./pages/PersonDetailPage";

const mocks = vi.hoisted(() => ({
  fetchSocialFeed: vi.fn(),
  fetchNotifications: vi.fn(),
  markNotificationRead: vi.fn(),
  markAllNotificationsRead: vi.fn(),
  fetchMyGist: vi.fn(),
  regenerateMyGist: vi.fn(),
  fetchPersonDetails: vi.fn(),
  searchPeople: vi.fn(),
  fetchMovieGenres: vi.fn(),
  fetchTvGenres: vi.fn(),
  discoverMovies: vi.fn(),
  discoverTv: vi.fn(),
}));

vi.mock("./context/AuthContext", () => ({
  useAuth: () => ({
    isAuthenticated: true,
    user: { id: "u1", username: "aarav", display_name: "Aarav" },
  }),
  useOptionalAuth: () => ({
    isAuthenticated: true,
    user: { id: "u1", username: "aarav", display_name: "Aarav" },
  }),
}));

vi.mock("./api/feedApi", () => ({
  fetchSocialFeed: mocks.fetchSocialFeed,
}));

vi.mock("./api/notificationApi", () => ({
  fetchNotifications: mocks.fetchNotifications,
  markNotificationRead: mocks.markNotificationRead,
  markAllNotificationsRead: mocks.markAllNotificationsRead,
  fetchUnreadNotificationCount: vi.fn().mockResolvedValue({ unread_count: 0 }),
}));

vi.mock("./api/gistApi", () => ({
  fetchMyGist: mocks.fetchMyGist,
  regenerateMyGist: mocks.regenerateMyGist,
}));

vi.mock("./api/movieApi", async () => {
  const actual = await vi.importActual("./api/movieApi");
  return {
    ...actual,
    fetchPersonDetails: mocks.fetchPersonDetails,
    searchPeople: mocks.searchPeople,
    fetchMovieGenres: mocks.fetchMovieGenres,
    fetchTvGenres: mocks.fetchTvGenres,
    discoverMovies: mocks.discoverMovies,
    discoverTv: mocks.discoverTv,
  };
});

describe("Phase 4.4 Community, Gist & Discovery", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("renders FeedPage with followed users' activities", async () => {
    mocks.fetchSocialFeed.mockResolvedValue({
      items: [
        {
          id: "rev:1",
          activity_type: "review_published",
          actor: { id: "u2", username: "diya", display_name: "Diya" },
          media: { tmdb_id: 27205, media_type: "movie", title: "Inception", release_year: 2010 },
          review: { id: "r1", title: "Pure cinema", body_preview: "Amazing score.", contains_spoilers: false },
          created_at: new Date().toISOString(),
        },
      ],
      has_next: false,
    });

    render(
      <MemoryRouter>
        <FeedPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("Diya")).toBeTruthy();
    expect(screen.getByText("Inception")).toBeTruthy();
    expect(screen.getByText("Pure cinema")).toBeTruthy();
  });

  it("renders NotificationsPage and marks all notifications read", async () => {
    mocks.fetchNotifications.mockResolvedValue({
      unread_count: 1,
      has_next: false,
      items: [
        {
          id: "n1",
          sender_id: "u2",
          sender: { id: "u2", username: "diya", display_name: "Diya" },
          notification_type: "new_follower",
          related_resource_id: "u2",
          related_resource_type: "user",
          message: "@diya started following you.",
          is_read: false,
          created_at: new Date().toISOString(),
        },
      ],
    });
    mocks.markAllNotificationsRead.mockResolvedValue({ unread_count: 0 });

    render(
      <MemoryRouter>
        <NotificationsPage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/@diya started following you/i)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Mark All as Read" }));

    await waitFor(() => {
      expect(mocks.markAllNotificationsRead).toHaveBeenCalled();
    });
    expect(screen.getByText("You are all caught up.")).toBeTruthy();
  });

  it("renders GistPage and ShareableGistCard with privacy toggles", async () => {
    mocks.fetchMyGist.mockResolvedValue({
      gist: {
        title: "The Plot-Twist Detective",
        allegations: ["Pauses every thriller at minute 42.", "Rewatches Nolan films yearly."],
        punchline: "Trusts nobody, especially the narrator.",
        confidence: 0.85,
        version: 2,
        provider_used: "gemini",
        insufficient_activity: false,
        evidence_snapshot: {
          watched_count: 18,
          rewatch_count: 4,
          top_genres: [{ name: "Thriller", count: 8 }],
          top_directors: [{ name: "Christopher Nolan", count: 4 }],
          top_actors: [],
        },
      },
    });

    render(
      <MemoryRouter>
        <GistPage />
      </MemoryRouter>
    );

    expect(await screen.findAllByText("The Plot-Twist Detective")).toHaveLength(2);
    const card = screen.getByTestId("shareable-gist-card");
    expect(card.textContent).toContain("@aarav");

    // Toggle off handle visibility on shareable card
    fireEvent.click(screen.getByLabelText(/Include @aarav/i));
    expect(card.textContent).not.toContain("@aarav");
  });

  it("renders PersonDetailPage separating acting and directing credits", async () => {
    mocks.fetchPersonDetails.mockResolvedValue({
      data: {
        id: 525,
        name: "Christopher Nolan",
        known_for_department: "Directing",
        biography: "Filmmaker.",
        known_for: [{ id: 27205, media_type: "movie", title: "Inception", release_date: "2010-07-16" }],
        acting_credits: [],
        directing_credits: [{ id: 27205, media_type: "movie", title: "Inception", release_date: "2010-07-16" }],
      },
    });

    render(
      <MemoryRouter initialEntries={["/people/525"]}>
        <Routes>
          <Route path="/people/:personId" element={<PersonDetailPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText("Christopher Nolan")).toBeTruthy();
    expect(screen.getByRole("tab", { name: "Directed (1)" })).toBeTruthy();
    expect(screen.getByText("Inception")).toBeTruthy();
  });

  it("renders GenreDiscoveryPage and switches between Movies and TV Shows", async () => {
    mocks.fetchMovieGenres.mockResolvedValue({ data: { genres: [{ id: 28, name: "Action" }] } });
    mocks.fetchTvGenres.mockResolvedValue({ data: { genres: [{ id: 10765, name: "Sci-Fi & Fantasy" }] } });
    mocks.discoverMovies.mockResolvedValue({
      data: {
        page: 1,
        total_pages: 1,
        results: [{ id: 100, title: "Mad Max", release_date: "2015-05-15" }],
      },
    });
    mocks.discoverTv.mockResolvedValue({
      data: {
        page: 1,
        total_pages: 1,
        results: [{ id: 200, name: "Dark", first_air_date: "2017-12-01" }],
      },
    });

    render(
      <MemoryRouter>
        <GenreDiscoveryPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("Mad Max")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "TV Shows" }));
    expect(await screen.findByText("Dark")).toBeTruthy();
  });
});
