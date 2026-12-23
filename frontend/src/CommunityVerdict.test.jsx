import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

import { AuthProvider } from "./context/AuthContext";
import CommunityVerdictChart from "./components/CommunityVerdictChart";
import MovieReviewsSection from "./components/MovieReviewsSection";

function jsonResponse(data, { status = 200 } = {}) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => null },
    text: async () => JSON.stringify(data),
  };
}

const ZERO_SUMMARY = {
  tmdb_id: 299534,
  media_type: "movie",
  total_votes: 0,
  leading_verdict: null,
  leading_percentage: 0,
  user_verdict_id: null,
  categories: [
    { verdict_id: "masterpiece", label: "Perfection", color: "#A855F7", count: 0, percentage: 0 },
    { verdict_id: "worth_it", label: "Go for it", color: "#2DD4BF", count: 0, percentage: 0 },
    { verdict_id: "one_time_watch", label: "Timepass", color: "#FBBF24", count: 0, percentage: 0 },
    { verdict_id: "skip", label: "Skip", color: "#FB7185", count: 0, percentage: 0 },
  ],
};

describe("Community Verdict + User Reviews Combined Section", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders CommunityVerdictChart zero-vote and populated states with exact colors and labels", () => {
    const { rerender } = render(
      <CommunityVerdictChart summary={ZERO_SUMMARY} isAuthenticated={false} />
    );

    expect(screen.getByText("Community Verdict")).toBeTruthy();
    expect(screen.getByTestId("verdict-leading-percentage").textContent).toBe("0%");
    expect(screen.getByTestId("verdict-total-votes").textContent).toBe("0 Votes");
    expect(screen.getByText("Perfection")).toBeTruthy();
    expect(screen.getByText("Go for it")).toBeTruthy();
    expect(screen.getByText("Timepass")).toBeTruthy();
    expect(screen.getByText("Skip")).toBeTruthy();

    const populated = {
      ...ZERO_SUMMARY,
      total_votes: 4,
      leading_verdict: { verdict_id: "worth_it", label: "Go for it", color: "#2DD4BF", count: 2, percentage: 50 },
      leading_percentage: 50,
      user_verdict_id: "worth_it",
      categories: [
        { verdict_id: "masterpiece", label: "Perfection", color: "#A855F7", count: 1, percentage: 25 },
        { verdict_id: "worth_it", label: "Go for it", color: "#2DD4BF", count: 2, percentage: 50 },
        { verdict_id: "one_time_watch", label: "Timepass", color: "#FBBF24", count: 1, percentage: 25 },
        { verdict_id: "skip", label: "Skip", color: "#FB7185", count: 0, percentage: 0 },
      ],
    };

    rerender(<CommunityVerdictChart summary={populated} isAuthenticated />);
    expect(screen.getByTestId("verdict-leading-percentage").textContent).toBe("50%");
    expect(screen.getByTestId("verdict-total-votes").textContent).toBe("4 Votes");
    expect(screen.getByTestId("verdict-segment-masterpiece").getAttribute("stroke")).toBe("#A855F7");
    expect(screen.getByTestId("verdict-segment-worth_it").getAttribute("stroke")).toBe("#2DD4BF");
    expect(screen.getByTestId("verdict-segment-one_time_watch").getAttribute("stroke")).toBe("#FBBF24");
    expect(screen.queryByTestId("verdict-segment-skip")).toBeNull();
  });

  it("renders Community Verdict above User Reviews, supports interactive voting, and preserves spoiler protection", async () => {
    let summaryState = { ...ZERO_SUMMARY };
    const fetchMock = vi.fn(async (url, opts = {}) => {
      const target = String(url);
      const method = String(opts.method || "GET").toUpperCase();

      if (target.includes("/api/auth/me")) {
        return jsonResponse({
          success: true,
          data: {
            authenticated: true,
            user: { id: "user-1", username: "alex_v", display_name: "Alex", onboarding_completed: true },
            csrf_token: "csrf-1",
          },
        });
      }
      if (target.includes("/api/verdicts")) {
        return jsonResponse({
          success: true,
          data: {
            verdicts: [
              { verdict_id: "masterpiece", name: "Masterpiece", emoji: "🏆", badge_color: "#A855F7" },
              { verdict_id: "worth_it", name: "Worth It", emoji: "👍", badge_color: "#2DD4BF" },
            ],
          },
        });
      }
      if (target.includes("/api/movies/299534/reviews")) {
        return jsonResponse({
          success: true,
          data: {
            items: [
              {
                id: "rev-1",
                user_id: "user-2",
                title: "Big finale",
                body: "Secret ending reveal here",
                contains_spoilers: true,
                verdict_id: "worth_it",
                verdict: { verdict_id: "worth_it", name: "Go for it", emoji: "👍", badge_color: "#2DD4BF" },
                likes_count: 3,
                comments_count: 1,
                liked_by_me: false,
                created_at: "2026-12-01T10:00:00+00:00",
                author: { id: "user-2", username: "sam_c", display_name: "Sam", profile_picture_url: "" },
              },
            ],
            total_count: 1,
            my_review: null,
            verdict_summary: summaryState,
          },
        });
      }
      if (target.includes("/api/movies/299534/verdict") && method === "PUT") {
        const body = JSON.parse(opts.body);
        summaryState = {
          ...ZERO_SUMMARY,
          total_votes: 1,
          leading_verdict: {
            verdict_id: body.verdict_id,
            label: body.verdict_id === "masterpiece" ? "Perfection" : "Go for it",
            color: body.verdict_id === "masterpiece" ? "#A855F7" : "#2DD4BF",
            count: 1,
            percentage: 100,
          },
          leading_percentage: 100,
          user_verdict_id: body.verdict_id,
          categories: ZERO_SUMMARY.categories.map((c) =>
            c.verdict_id === body.verdict_id ? { ...c, count: 1, percentage: 100 } : c
          ),
        };
        return jsonResponse({ success: true, data: { verdict_summary: summaryState } });
      }
      if (target.includes("/api/movies/299534/verdict") && method === "DELETE") {
        summaryState = { ...ZERO_SUMMARY };
        return jsonResponse({ success: true, data: { verdict_summary: summaryState } });
      }
      return jsonResponse({ success: true, data: {} });
    });

    vi.stubGlobal("fetch", fetchMock);

    render(
      <MemoryRouter>
        <AuthProvider>
          <MovieReviewsSection
            tmdbId={299534}
            mediaType="movie"
            movieTitle="Avengers: Endgame"
            isUpcoming={false}
          />
        </AuthProvider>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByTestId("community-verdict-section")).toBeTruthy();
      expect(screen.getByText(/Reviews \(1\)/)).toBeTruthy();
    });

    // Preserves Write a Review button and spoiler protection
    expect(screen.getByRole("button", { name: "Write a Review" })).toBeTruthy();
    expect(screen.queryByText("Secret ending reveal here")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Reveal Spoiler" }));
    expect(screen.getByText("Secret ending reveal here")).toBeTruthy();

    // First vote -> Go for it
    fireEvent.click(screen.getByRole("button", { name: /Go for it/i }));
    await waitFor(() => {
      expect(screen.getByTestId("verdict-leading-percentage").textContent).toBe("100%");
      expect(screen.getByTestId("verdict-total-votes").textContent).toBe("1 Vote");
    });

    // Change vote -> Perfection
    fireEvent.click(screen.getByRole("button", { name: /Perfection/i }));
    await waitFor(() => {
      expect(screen.getByTestId("verdict-segment-masterpiece")).toBeTruthy();
    });

    // Remove vote -> click selected Perfection again
    fireEvent.click(screen.getByRole("button", { name: /Perfection/i }));
    await waitFor(() => {
      expect(screen.getByTestId("verdict-total-votes").textContent).toBe("0 Votes");
    });
  });

  it("disables verdict voting when title is upcoming", () => {
    render(
      <CommunityVerdictChart summary={ZERO_SUMMARY} isAuthenticated isUpcoming onVote={vi.fn()} />
    );
    expect(screen.getByText("Verdict voting unlocks after release.")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Perfection/i }).disabled).toBe(true);
  });

  it("renders compact circular reviewer avatars, handles missing/broken fallbacks, and links to profiles on movie and TV cards", async () => {
    const mockReviews = [
      {
        id: "rev-img",
        user_id: "user-2",
        title: "Great cinematography",
        body: "Loved every frame.",
        contains_spoilers: false,
        verdict_id: "worth_it",
        verdict: { verdict_id: "worth_it", name: "Go for it", emoji: "👍", badge_color: "#2DD4BF" },
        likes_count: 2,
        comments_count: 0,
        liked_by_me: false,
        created_at: "2026-12-01T10:00:00+00:00",
        author: {
          id: "user-2",
          username: "sam_c",
          display_name: "Sam Carter",
          profile_picture_url: "https://example.com/sam.jpg",
        },
      },
      {
        id: "rev-no-img",
        user_id: "user-3",
        title: "Solid episode",
        body: "Strong pacing throughout.",
        contains_spoilers: false,
        verdict_id: "masterpiece",
        verdict: { verdict_id: "masterpiece", name: "Perfection", emoji: "🏆", badge_color: "#A855F7" },
        likes_count: 1,
        comments_count: 0,
        liked_by_me: false,
        created_at: "2026-12-02T10:00:00+00:00",
        author: {
          id: "user-3",
          username: "maya_k",
          display_name: "Maya Kapoor",
          profile_picture_url: "",
        },
      },
    ];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url) => {
        const target = String(url);
        if (target.includes("/api/auth/me")) {
          return jsonResponse({ success: true, data: { authenticated: false, user: null } });
        }
        if (target.includes("/api/verdicts")) {
          return jsonResponse({ success: true, data: { verdicts: [] } });
        }
        if (target.includes("/reviews")) {
          return jsonResponse({
            success: true,
            data: {
              items: mockReviews,
              total_count: 2,
              verdict_summary: ZERO_SUMMARY,
            },
          });
        }
        return jsonResponse({ success: true, data: {} });
      })
    );

    const { rerender } = render(
      <MemoryRouter>
        <AuthProvider>
          <MovieReviewsSection tmdbId={550} mediaType="movie" movieTitle="Fight Club" />
        </AuthProvider>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("Sam Carter")).toBeTruthy();
      expect(screen.getByText("Maya Kapoor")).toBeTruthy();
    });

    // Avatar URL rendered with compact circular class
    const samImg = screen.getByAltText("Sam Carter avatar");
    expect(samImg.getAttribute("src")).toBe("https://example.com/sam.jpg");
    expect(samImg.className).toContain("review-author-avatar");

    // Missing avatar renders initials fallback ("MK")
    const fallbacksBefore = screen.getAllByTestId("review-author-avatar-fallback");
    expect(fallbacksBefore).toHaveLength(1);
    expect(fallbacksBefore[0].textContent).toBe("MK");

    // Both avatar link and username link point to /users/user-2
    const samAvatarLink = screen.getByLabelText("View Sam Carter's profile");
    expect(samAvatarLink.getAttribute("href")).toBe("/users/user-2");
    expect(screen.getByText("Sam Carter").closest("a").getAttribute("href")).toBe("/users/user-2");

    // Entire review article is not wrapped in a link
    expect(screen.getByText("Loved every frame.").closest("a")).toBeNull();

    // Broken image triggers onError and switches to initials fallback ("SC")
    fireEvent.error(samImg);
    await waitFor(() => {
      expect(screen.queryByAltText("Sam Carter avatar")).toBeNull();
      const fallbacksAfter = screen.getAllByTestId("review-author-avatar-fallback");
      expect(fallbacksAfter).toHaveLength(2);
      expect(fallbacksAfter[0].textContent).toBe("SC");
    });

    // Consistent rendering on TV review cards
    rerender(
      <MemoryRouter>
        <AuthProvider>
          <MovieReviewsSection tmdbId={1399} mediaType="tv" movieTitle="Game of Thrones" />
        </AuthProvider>
      </MemoryRouter>
    );
    await waitFor(() => {
      expect(screen.getByText("Maya Kapoor")).toBeTruthy();
      expect(screen.getByLabelText("View Maya Kapoor's profile").getAttribute("href")).toBe(
        "/users/user-3"
      );
    });
  });
});
