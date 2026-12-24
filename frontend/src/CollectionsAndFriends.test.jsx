import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import MovieActivityControls from "./components/MovieActivityControls";
import MovieReviewsSection from "./components/MovieReviewsSection";
import CollectionDetailPage from "./pages/CollectionDetailPage";
import CollectionsPage from "./pages/CollectionsPage";
import FriendsPage from "./pages/FriendsPage";

const mocks = vi.hoisted(() => ({
  fetchPublicCollections: vi.fn(),
  fetchMyCollections: vi.fn(),
  createCollection: vi.fn(),
  fetchCollectionDetail: vi.fn(),
  reorderCollectionItems: vi.fn(),
  removeCollectionItem: vi.fn(),
  updateCollection: vi.fn(),
  deleteCollection: vi.fn(),
  fetchFriendSuggestions: vi.fn(),
  searchUsers: vi.fn(),
  followUser: vi.fn(),
  unfollowUser: vi.fn(),
  cancelFollowRequest: vi.fn(),
  fetchIncomingFollowRequests: vi.fn(),
  acceptFollowRequest: vi.fn(),
  declineFollowRequest: vi.fn(),
  fetchMediaActivity: vi.fn(),
  fetchMediaReviews: vi.fn(),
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

vi.mock("./api/collectionApi", () => ({
  fetchPublicCollections: mocks.fetchPublicCollections,
  fetchMyCollections: mocks.fetchMyCollections,
  createCollection: mocks.createCollection,
  fetchCollectionDetail: mocks.fetchCollectionDetail,
  reorderCollectionItems: mocks.reorderCollectionItems,
  removeCollectionItem: mocks.removeCollectionItem,
  updateCollection: mocks.updateCollection,
  deleteCollection: mocks.deleteCollection,
}));

vi.mock("./api/socialApi", () => ({
  fetchFriendSuggestions: mocks.fetchFriendSuggestions,
  searchUsers: mocks.searchUsers,
  followUser: mocks.followUser,
  unfollowUser: mocks.unfollowUser,
  cancelFollowRequest: mocks.cancelFollowRequest,
  fetchIncomingFollowRequests: mocks.fetchIncomingFollowRequests,
  acceptFollowRequest: mocks.acceptFollowRequest,
  declineFollowRequest: mocks.declineFollowRequest,
}));

vi.mock("./api/activityApi", () => ({
  fetchMediaActivity: mocks.fetchMediaActivity,
  markMediaWatched: vi.fn(),
  removeMediaWatched: vi.fn(),
  rewatchMedia: vi.fn(),
  addToWatchlist: vi.fn(),
  removeFromWatchlist: vi.fn(),
  likeMedia: vi.fn(),
  unlikeMedia: vi.fn(),
}));

vi.mock("./api/reviewApi", () => ({
  fetchMediaReviews: mocks.fetchMediaReviews,
  createReview: vi.fn(),
  updateReview: vi.fn(),
  deleteReview: vi.fn(),
  likeReview: vi.fn(),
  unlikeReview: vi.fn(),
}));

describe("Phase 4.3 Collections & Social Networking", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("renders CollectionsPage and supports creating a collection", async () => {
    mocks.fetchPublicCollections.mockResolvedValue({
      items: [
        {
          id: "c1",
          title: "Sci-Fi Classics",
          description: "Essential space and time travel",
          visibility: "public",
          share_slug: "scifi123",
          items_count: 2,
          items: [],
          owner: { id: "u2", username: "diya" },
        },
      ],
      has_next: false,
    });
    mocks.createCollection.mockResolvedValue({
      collection: {
        id: "c2",
        title: "Noir Nights",
        description: "Rainy detective stories",
        visibility: "public",
        share_slug: "noir456",
        items_count: 0,
        items: [],
        owner: { id: "u1", username: "aarav" },
      },
    });

    render(
      <MemoryRouter>
        <CollectionsPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("Sci-Fi Classics")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Create Collection" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.change(within(dialog).getByPlaceholderText("e.g. Late Night Neo-Noir"), {
      target: { value: "Noir Nights" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Create Collection" }));

    await waitFor(() => {
      expect(mocks.createCollection).toHaveBeenCalledWith({
        title: "Noir Nights",
        description: "",
        cover_image_url: "",
        visibility: "public",
      });
    });
    expect(await screen.findByText("Noir Nights")).toBeTruthy();
  });

  it("supports manual reordering and removal on CollectionDetailPage", async () => {
    const initial = {
      id: "c1",
      title: "Weekend Watch",
      description: "Top picks",
      visibility: "public",
      share_slug: "wknd1",
      is_owner: true,
      items_count: 2,
      owner: { id: "u1", username: "aarav" },
      items: [
        { tmdb_id: 10, media_type: "movie", title: "Movie One", release_year: 2020, position: 0 },
        { tmdb_id: 20, media_type: "tv", title: "Show Two", release_year: 2021, position: 1 },
      ],
    };
    mocks.fetchCollectionDetail.mockResolvedValue({ collection: initial });
    mocks.reorderCollectionItems.mockResolvedValue({
      collection: {
        ...initial,
        items: [initial.items[1], initial.items[0]],
      },
    });

    render(
      <MemoryRouter initialEntries={["/collections/wknd1"]}>
        <Routes>
          <Route path="/collections/:collectionRef" element={<CollectionDetailPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText("Movie One")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Move Show Two up" }));

    await waitFor(() => {
      expect(mocks.reorderCollectionItems).toHaveBeenCalledWith("c1", [
        { tmdb_id: 20, media_type: "tv" },
        { tmdb_id: 10, media_type: "movie" },
      ]);
    });
  });

  it("renders FriendsPage with compatibility scores, search, and follow toggle", async () => {
    mocks.fetchFriendSuggestions.mockResolvedValue({
      items: [
        {
          id: "u2",
          username: "diya_k",
          display_name: "Diya Kapoor",
          is_following: false,
          stats: { followers_count: 3, reviews_count: 5 },
          compatibility: {
            compatibility_score: 84,
            insufficient_overlap: false,
            shared_genres: ["Science Fiction", "Thriller"],
            common_watched_count: 4,
          },
        },
      ],
    });
    mocks.searchUsers.mockResolvedValue({ items: [], has_next: false });
    mocks.followUser.mockResolvedValue({
      target_user_id: "u2",
      is_following: true,
      followers_count: 4,
    });

    render(
      <MemoryRouter>
        <FriendsPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("84% Taste Match")).toBeTruthy();
    expect(screen.getByText("Science Fiction")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Follow" }));
    await waitFor(() => {
      expect(mocks.followUser).toHaveBeenCalledWith("u2");
    });
    expect(await screen.findByRole("button", { name: "Following" })).toBeTruthy();
  });

  it("supports Instagram-style private follow requests, cancel, accept, and decline on FriendsPage", async () => {
    mocks.fetchFriendSuggestions.mockResolvedValue({ items: [] });
    mocks.fetchIncomingFollowRequests.mockResolvedValue({
      items: [
        {
          id: "u9",
          username: "mira_p",
          display_name: "Mira Patel",
          is_following: false,
          request_pending: false,
        },
      ],
    });
    mocks.searchUsers.mockResolvedValue({
      items: [
        {
          id: "u3",
          username: "hidden_c",
          display_name: "Private User",
          profile_visibility: "private",
          is_following: false,
          request_pending: false,
          follow_status: "none",
        },
      ],
      has_next: false,
    });
    mocks.followUser.mockResolvedValue({
      target_user_id: "u3",
      is_following: false,
      request_pending: true,
      follow_status: "requested",
    });
    mocks.cancelFollowRequest.mockResolvedValue({
      target_user_id: "u3",
      is_following: false,
      request_pending: false,
      follow_status: "none",
    });
    mocks.acceptFollowRequest.mockResolvedValue({ requester_id: "u9", accepted: true });

    render(
      <MemoryRouter>
        <FriendsPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("Follow Requests (1)")).toBeTruthy();
    expect(screen.getByText("Private account · Follow to view stats")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Follow" }));
    await waitFor(() => expect(mocks.followUser).toHaveBeenCalledWith("u3"));
    expect(await screen.findByRole("button", { name: "Requested" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Requested" }));
    await waitFor(() => expect(mocks.cancelFollowRequest).toHaveBeenCalledWith("u3"));
    expect(await screen.findByRole("button", { name: "Follow" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Accept" }));
    await waitFor(() => expect(mocks.acceptFollowRequest).toHaveBeenCalledWith("u9"));
    await waitFor(() => expect(screen.queryByText("Follow Requests (1)")).toBeNull());
  });

  it("disables watched/review for upcoming titles while allowing watchlist and collection", async () => {
    mocks.fetchMediaActivity.mockResolvedValue({
      state: { watched: false, watch_count: 0, in_watchlist: false, liked: false },
    });
    mocks.fetchMediaReviews.mockResolvedValue({ items: [], total: 0 });
    const onOpenCollection = vi.fn();

    render(
      <MemoryRouter>
        <MovieActivityControls
          tmdbId={999}
          mediaType="movie"
          isUpcoming={true}
          releaseDateLabel="2028-05-01"
          onOpenAddToCollection={onOpenCollection}
        />
        <MovieReviewsSection
          tmdbId={999}
          mediaType="movie"
          movieTitle="Future Film"
          isUpcoming={true}
          releaseDateLabel="2028-05-01"
        />
      </MemoryRouter>
    );

    const watchBtn = await screen.findByRole("button", { name: "Mark Watched" });
    expect(watchBtn.disabled).toBe(true);
    expect(screen.getByRole("button", { name: "+ Rewatch" }).disabled).toBe(true);
    expect(screen.getByRole("button", { name: "+ Watchlist" }).disabled).toBe(false);
    expect(screen.getByRole("button", { name: "+ Collection" }).disabled).toBe(false);
    expect(screen.queryByRole("button", { name: "Write a Review" })).toBeNull();
    expect(screen.getByText(/Reviews unlock after release/i)).toBeTruthy();
  });

  it("hides Suggested Taste Matches immediately when typing in Friends search and renders RAID 404 page", async () => {
    const { default: NotFoundPage } = await import("./pages/NotFoundPage");
    mocks.fetchFriendSuggestions.mockResolvedValue({
      items: [{ id: "u2", username: "diya_k", display_name: "Diya Kapoor", is_following: false }],
    });
    mocks.fetchIncomingFollowRequests.mockResolvedValue({ items: [] });
    mocks.searchUsers.mockResolvedValue({ items: [], has_next: false });

    render(
      <MemoryRouter>
        <FriendsPage />
        <NotFoundPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("Suggested Taste Matches")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Search users by username or display name"), {
      target: { value: "nalla" },
    });
    expect(screen.queryByText("Suggested Taste Matches")).toBeNull();

    expect(screen.getByText(/doesn't exist on RAID/i)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Back to Discover" }).getAttribute("href")).toBe("/");
    expect(screen.queryByText(/Stage 1/i)).toBeNull();
  });

  it("renders valid, missing, and broken avatars with separate identity/action areas for long names on FriendsPage", async () => {
    mocks.fetchFriendSuggestions.mockResolvedValue({ items: [] });
    mocks.fetchIncomingFollowRequests.mockResolvedValue({ items: [] });
    mocks.searchUsers.mockResolvedValue({
      items: [
        {
          id: "u-valid",
          username: "diya_k",
          display_name: "Diya Kapoor",
          profile_picture_url: "https://example.com/diya.jpg",
          is_following: false,
          stats: { followers_count: 10, reviews_count: 4 },
        },
        {
          id: "u-missing",
          username: "extremely_long_username_for_testing_wrapping",
          display_name: "Alexandria Montgomery-Fitzwilliam III",
          profile_picture_url: "",
          is_following: true,
          stats: { followers_count: 2, reviews_count: 1 },
        },
        {
          id: "u-broken",
          username: "maya_broken",
          display_name: "Maya Kapoor",
          profile_picture_url: "https://invalid.example.com/404.png",
          is_following: false,
          stats: { followers_count: 0, reviews_count: 0 },
        },
      ],
      has_next: false,
    });

    render(
      <MemoryRouter>
        <FriendsPage />
      </MemoryRouter>
    );

    const validCard = await screen.findByTestId("user-card-u-valid");
    expect(validCard.querySelector(".friend-card-header")).toBeTruthy();
    expect(validCard.querySelector(".friend-card-actions")).toBeTruthy();
    const validImg = screen.getByAltText("Diya Kapoor");
    expect(validImg.getAttribute("src")).toBe("https://example.com/diya.jpg");
    expect(validImg.className).toContain("friend-avatar");

    // Missing profile picture renders initials fallback ("AM")
    const missingCard = screen.getByTestId("user-card-u-missing");
    const missingFallback = missingCard.querySelector("[data-testid='user-avatar-fallback']");
    expect(missingFallback?.textContent).toBe("AM");
    expect(missingCard.querySelector(".friend-display-name")?.textContent).toBe(
      "Alexandria Montgomery-Fitzwilliam III"
    );
    expect(
      missingCard.querySelector(".friend-card-actions a")?.getAttribute("href")
    ).toBe("/messages?to=u-missing");

    // Broken image triggers onError and switches to initials fallback ("MK")
    const brokenImg = screen.getByAltText("Maya Kapoor");
    fireEvent.error(brokenImg);
    await waitFor(() => {
      expect(screen.queryByAltText("Maya Kapoor")).toBeNull();
      const brokenCard = screen.getByTestId("user-card-u-broken");
      expect(brokenCard.querySelector("[data-testid='user-avatar-fallback']")?.textContent).toBe("MK");
    });
  });
});
