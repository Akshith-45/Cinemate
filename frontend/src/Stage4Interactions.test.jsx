import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import ShareMediaModal from "./components/ShareMediaModal";
import MessagesPage from "./pages/MessagesPage";

const mocks = vi.hoisted(() => ({
  fetchConversations: vi.fn(),
  fetchConversationMessages: vi.fn(),
  sendChatMessage: vi.fn(),
  markConversationRead: vi.fn(),
  searchGiphyGifs: vi.fn(),
  fetchTrendingGiphyGifs: vi.fn(),
  fetchGiphyGifById: vi.fn(),
  fetchGiphyGifsByIds: vi.fn(),
  createChatPoll: vi.fn(),
  voteChatPoll: vi.fn(),
  fetchJoinedCommunities: vi.fn(),
  searchMulti: vi.fn(),
  fetchMovieDetails: vi.fn(),
  fetchTvDetails: vi.fn(),
  fetchUserFollowing: vi.fn(),
  searchUsers: vi.fn(),
}));

vi.mock("./api/chatApi", () => ({
  fetchConversations: mocks.fetchConversations,
  fetchConversationMessages: mocks.fetchConversationMessages,
  sendChatMessage: mocks.sendChatMessage,
  markConversationRead: mocks.markConversationRead,
  createChatPoll: mocks.createChatPoll,
  voteChatPoll: mocks.voteChatPoll,
  createOrGetDirectConversation: vi.fn(),
  createGroupConversation: vi.fn(),
  editChatMessage: vi.fn(),
  deleteChatMessage: vi.fn(),
  toggleMessageReaction: vi.fn(),
  sendTypingIndicator: vi.fn().mockResolvedValue({}),
  addGroupMembers: vi.fn(),
  removeGroupMember: vi.fn(),
  buildChatEventsUrl: () => "/api/chat/events",
}));

vi.mock("./api/giphyApi", () => ({
  searchGiphyGifs: mocks.searchGiphyGifs,
  fetchTrendingGiphyGifs: mocks.fetchTrendingGiphyGifs,
  fetchGiphyGifById: mocks.fetchGiphyGifById,
  fetchGiphyGifsByIds: mocks.fetchGiphyGifsByIds,
  isGiphyConfigured: () => true,
}));

vi.mock("./api/communityApi", () => ({
  fetchJoinedCommunities: mocks.fetchJoinedCommunities,
  fetchCommunityDetails: vi.fn(),
}));

vi.mock("./api/movieApi", async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    searchMulti: mocks.searchMulti,
    fetchMovieDetails: mocks.fetchMovieDetails,
    fetchTvDetails: mocks.fetchTvDetails,
  };
});

vi.mock("./api/socialApi", () => ({
  fetchUserFollowing: mocks.fetchUserFollowing,
  searchUsers: mocks.searchUsers,
}));

vi.mock("./context/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "u1", username: "alex", display_name: "Alex" },
    isAuthenticated: true,
  }),
}));

describe("Stage 4 Chat Interactions, Sharing, GIFs & Polls", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((fn) => fn.mockReset());
    mocks.fetchUserFollowing.mockResolvedValue({ items: [] });
    mocks.markConversationRead.mockResolvedValue({});
  });

  afterEach(() => {
    cleanup();
  });

  it("supports movie/TV search attachment, GIF search, poll creation, and voting in group chat", async () => {
    const grp = {
      id: "grp-1",
      conversation_type: "group",
      group_name: "Friday Watch",
      participant_ids: ["u1", "u2"],
      participants: [
        { id: "u1", username: "alex", display_name: "Alex" },
        { id: "u2", username: "sam", display_name: "Sam" },
      ],
      unread_count: 0,
    };
    mocks.fetchConversations.mockResolvedValue({ items: [grp] });
    mocks.fetchJoinedCommunities.mockResolvedValue({ items: [] });
    mocks.fetchConversationMessages.mockResolvedValue({ items: [], has_more: false });

    mocks.searchMulti.mockResolvedValue({
      data: {
        results: [
          {
            id: 157336,
            media_type: "movie",
            title: "Interstellar",
            poster_path: "/interstellar.jpg",
            release_date: "2014-11-05",
          },
        ],
      },
    });
    mocks.fetchTrendingGiphyGifs.mockResolvedValue({
      configured: true,
      provider: "giphy",
      items: [
        {
          type: "gif",
          provider: "giphy",
          provider_id: "g-trend",
          url: "https://media.giphy.com/media/g-trend/200.gif",
          preview_url: "https://media.giphy.com/media/g-trend/100.gif",
          title: "Trending Cinema",
        },
      ],
    });
    mocks.searchGiphyGifs.mockResolvedValue({
      configured: true,
      provider: "giphy",
      items: [
        {
          type: "gif",
          provider: "giphy",
          provider_id: "gif-1",
          url: "https://media.giphy.com/media/gif-1/200.gif",
          preview_url: "https://media.giphy.com/media/gif-1/100.gif",
          title: "Popcorn",
          width: 200,
          height: 150,
        },
      ],
    });
    mocks.fetchGiphyGifById.mockResolvedValue({
      type: "gif",
      provider: "giphy",
      provider_id: "gif-1",
      url: "https://media.giphy.com/media/gif-1/200.gif",
      preview_url: "https://media.giphy.com/media/gif-1/100.gif",
      title: "Popcorn",
    });
    mocks.fetchGiphyGifsByIds.mockResolvedValue({
      configured: true,
      itemsById: {
        "gif-1": {
          type: "gif",
          provider: "giphy",
          provider_id: "gif-1",
          url: "https://media.giphy.com/media/gif-1/200.gif",
          preview_url: "https://media.giphy.com/media/gif-1/100.gif",
          title: "Popcorn",
        },
      },
      failedIds: [],
    });
    mocks.sendChatMessage.mockResolvedValue({
      message: {
        id: "m-att",
        conversation_id: "grp-1",
        sender_id: "u1",
        sender: { id: "u1", username: "alex", display_name: "Alex" },
        content: "Watch this!",
        attachments: [
          {
            type: "movie",
            tmdb_id: 157336,
            media_type: "movie",
            title: "Interstellar",
            poster_path: "/interstellar.jpg",
            release_year: "2014",
            detail_path: "/movies/157336",
          },
        ],
        reactions: {},
        created_at: "2026-12-22T12:00:00Z",
      },
    });
    mocks.createChatPoll.mockResolvedValue({
      poll: {
        id: "poll-1",
        question: "Movie tonight?",
        options: [
          { id: "o1", text: "Interstellar", vote_count: 0 },
          { id: "o2", text: "Dune", vote_count: 0 },
        ],
        total_votes: 0,
        allow_vote_change: false,
        is_closed: false,
      },
      message: {
        id: "m-poll",
        conversation_id: "grp-1",
        sender_id: "u1",
        sender: { id: "u1", username: "alex", display_name: "Alex" },
        content: "Movie tonight?",
        message_type: "poll",
        poll: {
          id: "poll-1",
          question: "Movie tonight?",
          options: [
            { id: "o1", text: "Interstellar", vote_count: 0 },
            { id: "o2", text: "Dune", vote_count: 0 },
          ],
          total_votes: 0,
          allow_vote_change: false,
          is_closed: false,
        },
        reactions: {},
        created_at: "2026-12-22T12:01:00Z",
      },
    });
    mocks.voteChatPoll.mockResolvedValue({
      poll: {
        id: "poll-1",
        question: "Movie tonight?",
        options: [
          { id: "o1", text: "Interstellar", vote_count: 1 },
          { id: "o2", text: "Dune", vote_count: 0 },
        ],
        total_votes: 1,
        my_vote_option_id: "o1",
        allow_vote_change: false,
        is_closed: false,
      },
    });

    render(
      <MemoryRouter initialEntries={["/messages"]}>
        <Routes>
          <Route path="/messages" element={<MessagesPage />} />
          <Route path="/messages/:conversationId" element={<MessagesPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByRole("heading", { name: "Friday Watch" })).toBeTruthy();
    await waitFor(() => {
      expect(mocks.fetchConversationMessages).toHaveBeenCalled();
    });

    // Search & attach Movie
    fireEvent.click(screen.getByRole("button", { name: "Attach content" }));
    const mediaSearchInput = await screen.findByLabelText(
      "Search movies or TV shows to attach",
      {},
      { timeout: 3000 }
    );
    fireEvent.change(mediaSearchInput, {
      target: { value: "Interstellar" },
    });
    const moviePick = await screen.findByText("Interstellar");
    fireEvent.click(moviePick);

    fireEvent.change(screen.getByLabelText("Message input"), { target: { value: "Watch this!" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByText("Watch this!")).toBeTruthy();
    expect(screen.getByText("2014 · Movie")).toBeTruthy();

    // Search GIF tab: loads trending, shows Powered by GIPHY, searches, and sends ID-only metadata
    fireEvent.click(screen.getByRole("button", { name: "Attach content" }));
    fireEvent.click(screen.getByRole("button", { name: "GIFs" }));
    expect(await screen.findByLabelText("Powered by GIPHY")).toBeTruthy();
    expect(await screen.findByAltText("Trending Cinema")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Search GIFs"), { target: { value: "popcorn" } });
    const popcornImg = await screen.findByAltText("Popcorn");
    expect(popcornImg).toBeTruthy();

    // Select & send GIF (persists provider_id only, resolves URL via GIPHY in CompactAttachment)
    mocks.sendChatMessage.mockResolvedValueOnce({
      message: {
        id: "m-gif",
        sender_id: "u1",
        content: "",
        attachments: [{ type: "gif", provider: "giphy", provider_id: "gif-1", title: "Popcorn", width: 200, height: 150 }],
        reactions: {},
        created_at: new Date().toISOString(),
      },
    });
    fireEvent.click(popcornImg.closest("button"));
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() => {
      expect(mocks.sendChatMessage).toHaveBeenLastCalledWith("grp-1", {
        content: "",
        attachments: [{ type: "gif", provider: "giphy", provider_id: "gif-1", title: "Popcorn", width: 200, height: 150 }],
        replyToId: null,
      });
    });
    expect(await screen.findByText("Powered by GIPHY")).toBeTruthy();

    // Create & vote on Poll
    fireEvent.click(screen.getByRole("button", { name: "Create poll" }));
    fireEvent.change(screen.getByLabelText("Poll question"), { target: { value: "Movie tonight?" } });
    fireEvent.change(screen.getByLabelText("Poll option 1"), { target: { value: "Interstellar" } });
    fireEvent.change(screen.getByLabelText("Poll option 2"), { target: { value: "Dune" } });
    fireEvent.click(screen.getByRole("button", { name: "Post Poll" }));

    expect(await screen.findByTestId("poll-card-poll-1")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Dune/i }));

    await waitFor(() => {
      expect(mocks.voteChatPoll).toHaveBeenCalledWith("grp-1", "poll-1", "o2");
    });
  });

  it("shares a movie/TV title from ShareMediaModal to a DM, group, or community channel", async () => {
    mocks.fetchConversations.mockResolvedValue({
      items: [
        {
          id: "dm-1",
          conversation_type: "direct",
          participants: [{ id: "u2", username: "sam", display_name: "Sam" }],
        },
      ],
    });
    mocks.fetchJoinedCommunities.mockResolvedValue({
      items: [{ id: "comm-1", name: "Sci-Fi", channels: [{ id: "ch-1", name: "general" }] }],
    });
    mocks.sendChatMessage.mockResolvedValue({ message: { id: "m-shared" } });

    render(
      <MemoryRouter>
        <ShareMediaModal
          isOpen={true}
          onClose={vi.fn()}
          tmdbId={299534}
          mediaType="movie"
          title="Avengers: Endgame"
          posterPath="/endgame.jpg"
          releaseYear="2019"
        />
      </MemoryRouter>
    );

    expect(await screen.findByText("Avengers: Endgame")).toBeTruthy();
    fireEvent.change(screen.getByPlaceholderText("YOU HAVE TO WATCH THIS!"), {
      target: { value: "Must watch!" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send in RAID" }));

    expect(await screen.findByText("Shared to conversation!")).toBeTruthy();
    expect(mocks.sendChatMessage).toHaveBeenCalledWith("dm-1", {
      content: "Must watch!",
      attachments: [
        expect.objectContaining({
          type: "movie",
          tmdb_id: 299534,
          title: "Avengers: Endgame",
        }),
      ],
    });
  });

  it("hydrates missing poster_path in CompactAttachment for shared movies and TV shows", async () => {
    const { default: CompactAttachment } = await import("./components/chat/CompactAttachment");
    mocks.fetchMovieDetails.mockResolvedValue({
      data: {
        id: 299534,
        title: "Avengers: Endgame",
        poster_path: "/endgame-hydrated.jpg",
        release_date: "2019-04-24",
        genres: [{ id: 12, name: "Adventure" }],
      },
    });
    mocks.fetchTvDetails.mockResolvedValue({
      data: {
        id: 1399,
        name: "Game of Thrones",
        poster_path: "/got-hydrated.jpg",
        first_air_date: "2011-04-17",
        genres: [{ id: 18, name: "Drama" }],
      },
    });

    render(
      <MemoryRouter>
        <CompactAttachment attachment={{ type: "movie", tmdb_id: 299534, title: "Avengers: Endgame" }} />
        <CompactAttachment attachment={{ type: "tv", tmdb_id: 1399, title: "Game of Thrones" }} />
      </MemoryRouter>
    );

    const movieImg = await screen.findByAltText("Avengers: Endgame");
    expect(movieImg.getAttribute("src")).toContain("/endgame-hydrated.jpg");
    expect(movieImg.closest("a")?.getAttribute("href")).toBe("/movies/299534");

    const tvImg = await screen.findByAltText("Game of Thrones");
    expect(tvImg.getAttribute("src")).toContain("/got-hydrated.jpg");
    expect(tvImg.closest("a")?.getAttribute("href")).toBe("/tv/1399");
  });
});
