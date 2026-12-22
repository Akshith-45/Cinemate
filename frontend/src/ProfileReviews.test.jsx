import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

import { AuthProvider } from "./context/AuthContext";
import ProfilePage from "./pages/ProfilePage";
import VerdictBadge from "./components/VerdictBadge";

function jsonResponse(data, { status = 200 } = {}) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => null },
    text: async () => JSON.stringify(data),
  };
}

describe("CineMate Profile & Reviews Experience", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders dynamic VerdictBadge from backend data and neutral fallback when unavailable", () => {
    const { rerender } = render(
      <VerdictBadge
        verdict={{
          verdict_id: "masterpiece",
          name: "Masterpiece",
          emoji: "🏆",
          badge_color: "#eab308",
          is_active: false,
        }}
        verdictId="masterpiece"
      />
    );
    expect(screen.getByText("Masterpiece")).toBeTruthy();
    expect(screen.getByText("🏆")).toBeTruthy();

    rerender(<VerdictBadge verdict={null} verdictId="removed_verdict" />);
    expect(screen.getByText("Verdict unavailable")).toBeTruthy();

    rerender(<VerdictBadge verdict={null} verdictId={null} />);
    expect(screen.getByText("Reviewed")).toBeTruthy();
  });

  it("renders own profile header, tabs, list/grid toggle, filters, search, and edit/like/comments actions", async () => {
    const calls = [];
    const ownerUser = {
      id: "user-1",
      username: "cine_alex",
      display_name: "Alex Rivera",
      bio: "Sci-fi and indie drama fan.",
      profile_picture_url: "",
      created_at: "2026-12-01T00:00:00+00:00",
      onboarding_completed: true,
      stats: { reviews_count: 2, followers_count: 0, following_count: 0 },
    };

    const movieReview = {
      id: "rev-1",
      user_id: "user-1",
      tmdb_id: 550,
      media_type: "movie",
      title: "Mind-bending classic",
      body: "Still holds up brilliantly.",
      contains_spoilers: false,
      verdict_id: "masterpiece",
      verdict: {
        verdict_id: "masterpiece",
        name: "Masterpiece",
        emoji: "🏆",
        badge_color: "#eab308",
        is_active: true,
      },
      movie_snapshot: { title: "Fight Club", release_year: 1999, poster_path: "/fc.jpg" },
      likes_count: 4,
      comments_count: 1,
      liked_by_me: false,
      created_at: "2026-12-10T10:00:00+00:00",
    };

    const tvReview = {
      id: "rev-2",
      user_id: "user-1",
      tmdb_id: 1399,
      media_type: "tv",
      title: "Epic fantasy",
      body: "Great world building.",
      contains_spoilers: false,
      verdict_id: "worth_it",
      verdict: null, // missing verdict metadata tests neutral fallback badge
      movie_snapshot: { title: "Game of Thrones", release_year: 2011, poster_path: "/got.jpg" },
      likes_count: 1,
      comments_count: 0,
      liked_by_me: false,
      created_at: "2026-12-11T10:00:00+00:00",
    };

    globalThis.fetch = vi.fn(async (url, opts = {}) => {
      const path = String(url).replace(/^https?:\/\/[^/]+\/api/, "");
      calls.push({ path, method: opts.method || "GET" });

      if (path === "/auth/me" || path === "/users/profile") {
        return jsonResponse({ success: true, data: { user: ownerUser } });
      }
      if (path.startsWith("/users/user-1/reviews")) {
        const u = new URL(`http://localhost${path}`);
        const mediaType = u.searchParams.get("media_type");
        const search = u.searchParams.get("search");
        let items = [movieReview, tvReview];
        if (mediaType === "tv") items = [tvReview];
        if (mediaType === "movie") items = [movieReview];
        if (search) {
          items = items.filter((r) =>
            r.movie_snapshot.title.toLowerCase().includes(search.toLowerCase())
          );
        }
        return jsonResponse({
          success: true,
          data: { items, total_count: items.length, has_more: false },
        });
      }
      if (path === "/reviews/rev-1/like" && opts.method === "POST") {
        return jsonResponse({ success: true, data: { likes_count: 5 } });
      }
      if (path.startsWith("/reviews/rev-1/comments")) {
        return jsonResponse({
          success: true,
          data: {
            items: [
              {
                id: "c-1",
                user_id: "user-2",
                body: "Totally agree!",
                likes_count: 0,
                liked_by_me: false,
                author: { username: "sam_film", display_name: "Sam" },
                created_at: "2026-12-12T00:00:00+00:00",
                replies: [],
              },
            ],
          },
        });
      }
      return jsonResponse({ success: true, data: {} });
    });

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/profile"]}>
          <Routes>
            <Route path="/profile" element={<ProfilePage />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    // Profile Header checks
    expect(await screen.findByText("Alex Rivera")).toBeTruthy();
    expect(screen.getByText("@cine_alex")).toBeTruthy();
    expect(screen.getByText("Sci-fi and indie drama fan.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Edit Profile" })).toBeTruthy();
    expect(screen.getByText(/Joined/)).toBeTruthy();

    // Review cards, verdict & neutral fallback badge
    expect(await screen.findByText("Fight Club")).toBeTruthy();
    expect(screen.getByText("Masterpiece")).toBeTruthy();
    expect(screen.getByText("Verdict unavailable")).toBeTruthy();

    // Switch List -> Grid
    fireEvent.click(screen.getByRole("button", { name: "Grid" }));
    expect(document.querySelector(".reviews-grid")).toBeTruthy();

    // Filter to TV Shows
    fireEvent.click(screen.getByRole("tab", { name: "TV Shows" }));
    await waitFor(() => {
      expect(screen.queryByText("Fight Club")).toBeNull();
      expect(screen.getByText("Game of Thrones")).toBeTruthy();
    });

    // Switch back to All Reviews & test Like + Comments modal
    fireEvent.click(screen.getByRole("tab", { name: "All Reviews" }));
    await screen.findByText("Fight Club");

    const likeBtn = screen.getAllByRole("button", { name: /4/ })[0];
    fireEvent.click(likeBtn);
    await screen.findByRole("button", { name: /5/ });

    fireEvent.click(screen.getByRole("button", { name: /1 Comments/ }));
    expect(await screen.findByText("Totally agree!")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Close comments" }));

    // Collections tab renders real ProfileCollectionsSection
    fireEvent.click(screen.getByRole("button", { name: "Collections" }));
    expect(screen.getByRole("button", { name: "New Collection" })).toBeTruthy();
  });

  it("hides edit controls on another user's private profile", async () => {
    globalThis.fetch = vi.fn(async (url) => {
      const path = String(url).replace(/^https?:\/\/[^/]+\/api/, "");
      if (path === "/auth/me") {
        return jsonResponse({
          success: true,
          data: { user: { id: "viewer-1", username: "viewer", display_name: "Viewer" } },
        });
      }
      if (path === "/users/private-2") {
        return jsonResponse({
          success: true,
          data: {
            user: {
              id: "private-2",
              username: "secret_cinephile",
              display_name: "Secret Cinephile",
              profile_visibility: "private",
            },
          },
        });
      }
      return jsonResponse({ success: true, data: {} });
    });

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/users/private-2"]}>
          <Routes>
            <Route path="/users/:userId" element={<ProfilePage />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    expect(await screen.findByText("Secret Cinephile")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Edit Profile" })).toBeNull();
    expect(screen.getByText("Reviews are private")).toBeTruthy();
  });

  it("displays friend's Gist preview and Gist tab on /users/:userId without leaking viewer's Gist", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.url;
      if (url.includes("/api/auth/me")) {
        return jsonResponse({
          success: true,
          data: {
            authenticated: true,
            user: { id: "user-a", username: "user_a", display_name: "User A", onboarding_completed: true },
          },
        });
      }
      if (url.endsWith("/api/users/friend-b")) {
        return jsonResponse({
          success: true,
          data: {
            user: {
              id: "friend-b",
              username: "friend_b",
              display_name: "Friend B",
              privacy_settings: { profile_visibility: "public", show_gist: true, show_reviews: true },
              stats: { reviews_count: 1, followers_count: 2, following_count: 3 },
            },
          },
        });
      }
      if (url.endsWith("/api/users/friend-b/profile-gist")) {
        return jsonResponse({
          success: true,
          data: {
            status: "ready",
            gist: {
              id: "g-friend-b",
              user_id: "friend-b",
              version: 2,
              confidence: 0.85,
              insufficient_activity: false,
              gist: {
                status: "ready",
                title: "Delulu Psychological Thriller Merchant",
                allegation: "Bro trusts nobody in a 2-hour movie.",
                roast: "You pause every 4 minutes to build a conspiracy board.",
                allegations: ["Watched Shutter Island 3 times."],
                red_flags: ["Zero trust in reliable narrators"],
                green_flags: ["Respects tight screenplay payoffs"],
                obsessions: ["Director: Christopher Nolan (3x)"],
                evidence_highlights: ["Watched: Shutter Island, Inception"],
                punchline: "Still checking if the top stopped spinning.",
              },
            },
          },
        });
      }
      if (url.includes("/api/users/friend-b/reviews")) {
        return jsonResponse({ success: true, data: { items: [], total: 0, has_next: false } });
      }
      return jsonResponse({ success: true, data: {} });
    });

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/users/friend-b"]}>
          <Routes>
            <Route path="/users/:userId" element={<ProfilePage />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    expect(await screen.findByText("Friend B")).toBeTruthy();
    expect(await screen.findByTestId("profile-gist-preview")).toBeTruthy();
    expect(screen.getByText("Delulu Psychological Thriller Merchant")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "View Cinematic Gist" }));

    const gistTab = await screen.findByTestId("profile-gist-tab");
    expect(gistTab).toBeTruthy();
    expect(screen.getByText("You pause every 4 minutes to build a conspiracy board.")).toBeTruthy();
    expect(screen.getByText("Watched Shutter Island 3 times.")).toBeTruthy();
    expect(screen.getByText("Director: Christopher Nolan (3x)")).toBeTruthy();
    expect(screen.getByText(/Still checking if the top stopped spinning/i)).toBeTruthy();
  });

  it("displays backend-provided Gist progress and handles missing progress gracefully on ProfilePage", async () => {
    for (const includeProgress of [true, false]) {
      vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
        const url = typeof input === "string" ? input : input.url;
        if (url.includes("/api/auth/me")) {
          return jsonResponse({
            success: true,
            data: { user: { id: "user-a", username: "usera", display_name: "User A", role: "user" } },
          });
        }
        if (url.includes("/api/users/user-a/profile-gist")) {
          return jsonResponse({
            success: true,
            data: {
              gist: {
                version: 1,
                confidence: 0.0,
                insufficient_activity: true,
                gist: {
                  status: "insufficient_activity",
                  ...(includeProgress ? { progress: { current_signals: 1, required_signals: 3 } } : {}),
                  headline: "Still in the Opening Credits",
                  verdict_line:
                    "Log at least 3 cinematic signals (watches, ratings, rewatches, likes, or reviews) to unlock your Cinematic Gist.",
                },
              },
            },
          });
        }
        if (url.includes("/api/users/profile")) {
          return jsonResponse({
            success: true,
            data: {
              user: { id: "user-a", username: "usera", display_name: "User A" },
              stats: { watched_count: 8, watchlist_count: 0, reviews_count: 0, followers_count: 0, following_count: 0 },
            },
          });
        }
        if (url.includes("/api/users/user-a/reviews")) {
          return jsonResponse({ success: true, data: { items: [], total: 0, has_next: false } });
        }
        return jsonResponse({ success: true, data: {} });
      });

      render(
        <AuthProvider>
          <MemoryRouter initialEntries={["/profile?tab=gist"]}>
            <Routes>
              <Route path="/profile" element={<ProfilePage />} />
            </Routes>
          </MemoryRouter>
        </AuthProvider>
      );

      const gistTab = await screen.findByTestId("profile-gist-tab");
      expect(gistTab).toBeTruthy();
      expect(await screen.findByText("Still in the Opening Credits")).toBeTruthy();
      expect(screen.getByText(/at least 3 cinematic signals/i)).toBeTruthy();
      if (includeProgress) {
        expect(screen.getByText("1 / 3 signals logged")).toBeTruthy();
      } else {
        expect(screen.queryByText(/signals logged/i)).toBeNull();
      }
      cleanup();
      vi.restoreAllMocks();
    }
  });
});
