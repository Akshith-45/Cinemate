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
    { verdict_id: "masterpiece", label: "Masterpiece", emoji: "🏆", color: "#eab308", count: 0, percentage: 0 },
    { verdict_id: "worth_it", label: "Worth Watching", emoji: "🍿", color: "#10b981", count: 0, percentage: 0 },
    { verdict_id: "one_time_watch", label: "One-Time Watch", emoji: "👍", color: "#3b82f6", count: 0, percentage: 0 },
    { verdict_id: "skip", label: "Skip", emoji: "⏭️", color: "#ef4444", count: 0, percentage: 0 },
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
    expect(screen.getByText("Masterpiece")).toBeTruthy();
    expect(screen.getByText("Worth Watching")).toBeTruthy();
    expect(screen.getByText("One-Time Watch")).toBeTruthy();
    expect(screen.getByText("Skip")).toBeTruthy();

    const populated = {
      ...ZERO_SUMMARY,
      total_votes: 4,
      leading_verdict: { verdict_id: "worth_it", label: "Worth Watching", emoji: "🍿", color: "#10b981", count: 2, percentage: 50 },
      leading_percentage: 50,
      user_verdict_id: "worth_it",
      categories: [
        { verdict_id: "masterpiece", label: "Masterpiece", emoji: "🏆", color: "#eab308", count: 1, percentage: 25 },
        { verdict_id: "worth_it", label: "Worth Watching", emoji: "🍿", color: "#10b981", count: 2, percentage: 50 },
        { verdict_id: "one_time_watch", label: "One-Time Watch", emoji: "👍", color: "#3b82f6", count: 1, percentage: 25 },
        { verdict_id: "skip", label: "Skip", emoji: "⏭️", color: "#ef4444", count: 0, percentage: 0 },
      ],
    };

    rerender(<CommunityVerdictChart summary={populated} isAuthenticated />);
    expect(screen.getByTestId("verdict-leading-percentage").textContent).toBe("50%");
    expect(screen.getByTestId("verdict-total-votes").textContent).toBe("4 Votes");
    expect(screen.getByTestId("verdict-segment-masterpiece").getAttribute("stroke")).toBe("#eab308");
    expect(screen.getByTestId("verdict-segment-worth_it").getAttribute("stroke")).toBe("#10b981");
    expect(screen.getByTestId("verdict-segment-one_time_watch").getAttribute("stroke")).toBe("#3b82f6");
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
              { verdict_id: "masterpiece", name: "Masterpiece", emoji: "🏆", badge_color: "#eab308" },
              { verdict_id: "worth_it", name: "Worth Watching", emoji: "🍿", badge_color: "#10b981" },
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
                verdict: { verdict_id: "worth_it", name: "Worth Watching", emoji: "🍿", badge_color: "#10b981" },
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
            label: body.verdict_id === "masterpiece" ? "Masterpiece" : "Worth Watching",
            emoji: body.verdict_id === "masterpiece" ? "🏆" : "🍿",
            color: body.verdict_id === "masterpiece" ? "#eab308" : "#10b981",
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

    // First vote -> Worth Watching
    fireEvent.click(screen.getByRole("button", { name: /Worth Watching/i }));
    await waitFor(() => {
      expect(screen.getByTestId("verdict-leading-percentage").textContent).toBe("100%");
      expect(screen.getByTestId("verdict-total-votes").textContent).toBe("1 Vote");
    });

    // Change vote -> Masterpiece
    fireEvent.click(screen.getByRole("button", { name: /Masterpiece/i }));
    await waitFor(() => {
      expect(screen.getByTestId("verdict-segment-masterpiece")).toBeTruthy();
    });

    // Remove vote -> click selected Masterpiece again
    fireEvent.click(screen.getByRole("button", { name: /Masterpiece/i }));
    await waitFor(() => {
      expect(screen.getByTestId("verdict-total-votes").textContent).toBe("0 Votes");
    });
  });

  it("disables verdict voting when title is upcoming", () => {
    render(
      <CommunityVerdictChart summary={ZERO_SUMMARY} isAuthenticated isUpcoming onVote={vi.fn()} />
    );
    expect(screen.getByText("Verdict voting unlocks after release.")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Masterpiece/i }).disabled).toBe(true);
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

  it("supports mobile-first inline review creation/editing and progressive review loading (3 -> +6)", async () => {
    const allReviews = Array.from({ length: 10 }, (_, idx) => ({
      id: `prog-rev-${idx + 1}`,
      user_id: `u-${idx + 10}`,
      title: `Review Title ${idx + 1}`,
      body: `Review Body ${idx + 1}`,
      contains_spoilers: false,
      verdict_id: "worth_it",
      verdict: { verdict_id: "worth_it", name: "Worth Watching", emoji: "🍿", badge_color: "#10b981" },
      likes_count: idx,
      comments_count: 0,
      liked_by_me: false,
      created_at: "2026-12-01T10:00:00+00:00",
      author: { id: `u-${idx + 10}`, username: `user_${idx + 1}`, display_name: `Reviewer ${idx + 1}`, profile_picture_url: "" },
    }));

    let userReview = null;

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url, opts = {}) => {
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
                { verdict_id: "masterpiece", name: "Masterpiece", emoji: "🏆", badge_color: "#eab308" },
                { verdict_id: "worth_it", name: "Worth Watching", emoji: "🍿", badge_color: "#10b981" },
              ],
            },
          });
        }
        if (target.includes("/api/movies/603/reviews") && method === "GET") {
          const parsed = new URL(target, "http://localhost");
          const skip = Number(parsed.searchParams.get("skip") || 0);
          const limit = Number(parsed.searchParams.get("limit") || 3);
          const combined = userReview ? [userReview, ...allReviews] : allReviews;
          return jsonResponse({
            success: true,
            data: {
              items: combined.slice(skip, skip + limit),
              total_count: combined.length,
              my_review: userReview,
              verdict_summary: ZERO_SUMMARY,
            },
          });
        }
        if (target.includes("/api/movies/603/reviews") && method === "POST") {
          const body = JSON.parse(opts.body);
          userReview = {
            id: "prog-rev-mine",
            user_id: "user-1",
            title: body.title,
            body: body.body,
            contains_spoilers: body.contains_spoilers,
            verdict_id: body.verdict_id,
            verdict: { verdict_id: "masterpiece", name: "Masterpiece", emoji: "🏆", badge_color: "#eab308" },
            likes_count: 0,
            comments_count: 0,
            liked_by_me: false,
            created_at: "2026-12-03T10:00:00+00:00",
            author: { id: "user-1", username: "alex_v", display_name: "Alex", profile_picture_url: "" },
          };
          return jsonResponse({ success: true, data: { review: userReview } }, { status: 201 });
        }
        if (target.includes("/api/reviews/prog-rev-mine") && method === "PUT") {
          const body = JSON.parse(opts.body);
          userReview = { ...userReview, ...body };
          return jsonResponse({ success: true, data: { review: userReview } });
        }
        return jsonResponse({ success: true, data: {} });
      })
    );

    render(
      <MemoryRouter>
        <AuthProvider>
          <MovieReviewsSection tmdbId={603} mediaType="movie" movieTitle="The Matrix" />
        </AuthProvider>
      </MemoryRouter>
    );

    // Initially shows 3 reviews out of 10 + View More Reviews button
    await waitFor(() => {
      expect(screen.getByText("Reviews (10)")).toBeTruthy();
      expect(screen.getByText("Review Body 1")).toBeTruthy();
      expect(screen.getByText("Review Body 3")).toBeTruthy();
    });
    expect(screen.queryByText("Review Body 4")).toBeNull();
    expect(screen.getByTestId("view-more-reviews-btn")).toBeTruthy();

    // First click reveals +6 reviews (9 total shown)
    fireEvent.click(screen.getByTestId("view-more-reviews-btn"));
    await waitFor(() => {
      expect(screen.getByText("Review Body 9")).toBeTruthy();
    });
    expect(screen.queryByText("Review Body 10")).toBeNull();

    // Second click reveals final review (10 total) and shows end-of-reviews state
    fireEvent.click(screen.getByTestId("view-more-reviews-btn"));
    await waitFor(() => {
      expect(screen.getByText("Review Body 10")).toBeTruthy();
      expect(screen.getByTestId("all-reviews-shown").textContent).toContain("All 10 reviews shown");
    });

    // Inline review creation (no modal, no body scroll lock)
    fireEvent.click(screen.getByRole("button", { name: "Write a Review" }));
    expect(screen.getByTestId("inline-review-form")).toBeTruthy();
    expect(document.body.style.overflow).not.toBe("hidden");

    fireEvent.change(screen.getByPlaceholderText("Summarize your take in a few words..."), {
      target: { value: "Timeless sci-fi" },
    });
    fireEvent.change(screen.getByPlaceholderText("Share what worked, what didn't, and who it's for..."), {
      target: { value: "Still groundbreaking." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Publish Review" }));

    await waitFor(() => {
      expect(screen.queryByTestId("inline-review-form")).toBeNull();
      expect(screen.getByText("Still groundbreaking.")).toBeTruthy();
      expect(screen.getByRole("button", { name: "Edit Your Review" })).toBeTruthy();
    });

    // Edit inline form prepopulates & Cancel collapses cleanly
    fireEvent.click(screen.getByRole("button", { name: "Edit Your Review" }));
    const editForm = screen.getByTestId("inline-review-form");
    expect(editForm).toBeTruthy();
    expect(screen.getByDisplayValue("Timeless sci-fi")).toBeTruthy();
    expect(screen.getByDisplayValue("Still groundbreaking.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByTestId("inline-review-form")).toBeNull();
  });
});
