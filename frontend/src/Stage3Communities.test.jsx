import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import MessagesPage from "./pages/MessagesPage";

const mocks = vi.hoisted(() => ({
  fetchConversations: vi.fn(),
  fetchConversationMessages: vi.fn(),
  sendChatMessage: vi.fn(),
  markConversationRead: vi.fn(),
  fetchJoinedCommunities: vi.fn(),
  discoverCommunities: vi.fn(),
  createCommunity: vi.fn(),
  joinCommunity: vi.fn(),
  fetchCommunityDetails: vi.fn(),
  createCommunityChannel: vi.fn(),
  fetchUserFollowing: vi.fn(),
  searchUsers: vi.fn(),
}));

vi.mock("./api/chatApi", () => ({
  fetchConversations: mocks.fetchConversations,
  fetchConversationMessages: mocks.fetchConversationMessages,
  sendChatMessage: mocks.sendChatMessage,
  markConversationRead: mocks.markConversationRead,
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

vi.mock("./api/communityApi", () => ({
  fetchJoinedCommunities: mocks.fetchJoinedCommunities,
  discoverCommunities: mocks.discoverCommunities,
  createCommunity: mocks.createCommunity,
  joinCommunity: mocks.joinCommunity,
  fetchCommunityDetails: mocks.fetchCommunityDetails,
  createCommunityChannel: mocks.createCommunityChannel,
  updateCommunity: vi.fn(),
  deleteCommunity: vi.fn(),
  leaveCommunity: vi.fn(),
  requestCommunityMembership: vi.fn(),
  fetchCommunityRequests: vi.fn().mockResolvedValue({ items: [] }),
  reviewCommunityRequest: vi.fn(),
  fetchCommunityMembers: vi.fn().mockResolvedValue({ items: [] }),
  updateCommunityMemberRole: vi.fn(),
  removeCommunityMember: vi.fn(),
  updateCommunityChannel: vi.fn(),
  deleteCommunityChannel: vi.fn(),
}));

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

describe("Stage 3 Communities & Channel Messaging UI", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((fn) => fn.mockReset());
    mocks.fetchConversations.mockResolvedValue({ items: [] });
    mocks.fetchUserFollowing.mockResolvedValue({ items: [] });
    mocks.markConversationRead.mockResolvedValue({});
  });

  afterEach(() => {
    cleanup();
  });

  it("discovers, joins, creates channels, and sends messages in a community", async () => {
    const joinedComm = {
      id: "comm-1",
      name: "Sci-Fi Club",
      description: "All things sci-fi",
      icon: "SF",
      visibility: "public",
      member_count: 12,
      my_role: "owner",
      is_member: true,
      channels: [
        { id: "ch-1", name: "general", channel_slug: "general", description: "General chat" },
        { id: "ch-2", name: "movie-talk", channel_slug: "movie-talk", description: "Movie talk" },
      ],
    };

    mocks.fetchJoinedCommunities
      .mockResolvedValueOnce({ items: [] })
      .mockResolvedValue({ items: [joinedComm] });
    mocks.discoverCommunities.mockResolvedValue({
      items: [{ ...joinedComm, is_member: false }],
    });
    mocks.joinCommunity.mockResolvedValue({ community: joinedComm });
    mocks.fetchCommunityDetails.mockResolvedValue({
      community: {
        ...joinedComm,
        channels: [
          ...joinedComm.channels,
          { id: "ch-3", name: "spoilers", channel_slug: "spoilers", description: "Spoilers" },
        ],
      },
    });
    mocks.createCommunityChannel.mockResolvedValue({
      channel: { id: "ch-3", name: "spoilers", channel_slug: "spoilers", description: "Spoilers" },
    });
    mocks.fetchConversationMessages.mockResolvedValue({ items: [], has_more: false });
    mocks.sendChatMessage.mockResolvedValue({
      message: {
        id: "cm-1",
        conversation_id: "ch-1",
        sender_id: "u1",
        sender: { id: "u1", username: "alex", display_name: "Alex" },
        content: "Welcome to #general!",
        attachments: [],
        reactions: {},
        created_at: "2026-12-22T12:00:00Z",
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

    // Open Communities hub (defaults to Discover)
    fireEvent.click(screen.getByRole("button", { name: "Communities" }));
    expect(await screen.findByText(/Sci-Fi Club/i)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Join Community" }));
    expect((await screen.findAllByText("# general")).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("# movie-talk")).toBeTruthy();

    // Send a message in #general
    fireEvent.change(screen.getByLabelText("Message input"), { target: { value: "Welcome to #general!" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("Welcome to #general!")).toBeTruthy();

    // Owner creates #spoilers channel
    fireEvent.click(screen.getByRole("button", { name: "+ Add" }));
    fireEvent.change(screen.getByLabelText("New channel name"), { target: { value: "spoilers" } });
    fireEvent.click(screen.getByRole("button", { name: "Create Channel" }));

    await waitFor(() => {
      expect(mocks.createCommunityChannel).toHaveBeenCalledWith("comm-1", {
        name: "spoilers",
        description: "",
      });
    });
  });
});
