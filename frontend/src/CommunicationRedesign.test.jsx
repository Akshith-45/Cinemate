import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import ShareMediaModal from "./components/ShareMediaModal";
import MessagesPage from "./pages/MessagesPage";
import { formatConversationPreview, formatMessagePreview } from "./utils/chatPreview";

const mocks = vi.hoisted(() => ({
  fetchConversations: vi.fn(),
  fetchMessageRequests: vi.fn(),
  acceptMessageRequest: vi.fn(),
  declineMessageRequest: vi.fn(),
  createOrGetDirectConversation: vi.fn(),
  createGroupConversation: vi.fn(),
  updateGroupConversation: vi.fn(),
  updateGroupMemberRole: vi.fn(),
  invokeCineBot: vi.fn(),
  fetchConversationMessages: vi.fn(),
  sendChatMessage: vi.fn(),
  editChatMessage: vi.fn(),
  deleteChatMessage: vi.fn(),
  toggleMessageReaction: vi.fn(),
  markConversationRead: vi.fn(),
  sendTypingIndicator: vi.fn(),
  addGroupMembers: vi.fn(),
  removeGroupMember: vi.fn(),
  createChatPoll: vi.fn(),
  voteChatPoll: vi.fn(),
  fetchJoinedCommunities: vi.fn(),
  fetchCommunityDetails: vi.fn(),
  discoverCommunities: vi.fn(),
  searchUsers: vi.fn(),
  fetchUserFollowing: vi.fn(),
}));

vi.mock("./api/chatApi", () => ({
  fetchConversations: mocks.fetchConversations,
  fetchMessageRequests: mocks.fetchMessageRequests,
  acceptMessageRequest: mocks.acceptMessageRequest,
  declineMessageRequest: mocks.declineMessageRequest,
  createOrGetDirectConversation: mocks.createOrGetDirectConversation,
  createGroupConversation: mocks.createGroupConversation,
  updateGroupConversation: mocks.updateGroupConversation,
  updateGroupMemberRole: mocks.updateGroupMemberRole,
  invokeCineBot: mocks.invokeCineBot,
  fetchConversationMessages: mocks.fetchConversationMessages,
  sendChatMessage: mocks.sendChatMessage,
  editChatMessage: mocks.editChatMessage,
  deleteChatMessage: mocks.deleteChatMessage,
  toggleMessageReaction: mocks.toggleMessageReaction,
  markConversationRead: mocks.markConversationRead,
  sendTypingIndicator: mocks.sendTypingIndicator,
  addGroupMembers: mocks.addGroupMembers,
  removeGroupMember: mocks.removeGroupMember,
  createChatPoll: mocks.createChatPoll,
  voteChatPoll: mocks.voteChatPoll,
  buildChatEventsUrl: () => "/api/chat/events",
}));

vi.mock("./api/communityApi", () => ({
  fetchJoinedCommunities: mocks.fetchJoinedCommunities,
  fetchCommunityDetails: mocks.fetchCommunityDetails,
  discoverCommunities: mocks.discoverCommunities,
  createCommunity: vi.fn(),
  joinCommunity: vi.fn(),
  requestCommunityMembership: vi.fn(),
}));

vi.mock("./api/socialApi", () => ({
  searchUsers: mocks.searchUsers,
  fetchUserFollowing: mocks.fetchUserFollowing,
}));

vi.mock("./context/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "u1", username: "alex", display_name: "Alex" },
    isAuthenticated: true,
  }),
}));

describe("CineMate Communication Redesign", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((fn) => fn.mockReset());
    mocks.fetchUserFollowing.mockResolvedValue({
      items: [{ id: "u2", username: "sam", display_name: "Sam" }],
    });
    mocks.fetchJoinedCommunities.mockResolvedValue({ items: [] });
    mocks.discoverCommunities.mockResolvedValue({ items: [] });
    mocks.markConversationRead.mockResolvedValue({});
    mocks.sendTypingIndicator.mockResolvedValue({});
  });

  afterEach(() => {
    cleanup();
  });

  it("formats semantic conversation previews and normalizes legacy attachment prefixes", () => {
    expect(formatMessagePreview({ content: "Hello world", attachments: [{ type: "movie" }] })).toBe(
      "Hello world"
    );
    expect(formatMessagePreview({ content: "", attachments: [{ type: "movie", title: "Dune" }] })).toBe(
      "Shared a movie"
    );
    expect(formatMessagePreview({ content: "", attachments: [{ type: "tv", title: "From" }] })).toBe(
      "Shared a TV show"
    );
    expect(
      formatMessagePreview({
        content: "",
        attachments: [{ type: "gif", title: "Dog Side Eyes GIF" }],
      })
    ).toBe("Sent a GIF");
    expect(formatMessagePreview({ content: "Q", message_type: "poll" })).toBe("Created a poll");
    expect(
      formatConversationPreview({
        last_message: { preview: "[GIF] Dog Side Eyes GIF", message_type: "attachment" },
      })
    ).toBe("Sent a GIF");
  });

  it("renders unified DM, Groups, and Communities tabs with Message Requests and sender identities", async () => {
    const dmAccepted = {
      id: "c1",
      conversation_type: "direct",
      request_status: "accepted",
      participants: [
        { id: "u1", username: "alex", display_name: "Alex", online: true },
        { id: "u2", username: "sam", display_name: "Sam Carter", online: true },
      ],
      last_message: { preview: "[GIF] Dog Side Eyes GIF", message_type: "attachment" },
      unread_count: 0,
    };
    const pendingReq = {
      id: "c2",
      conversation_type: "direct",
      request_status: "pending",
      requester_id: "u3",
      recipient_id: "u1",
      participants: [
        { id: "u1", username: "alex", display_name: "Alex" },
        { id: "u3", username: "riley", display_name: "Riley Quinn" },
      ],
      unread_count: 0,
    };

    mocks.fetchConversations.mockResolvedValue({ items: [dmAccepted] });
    mocks.fetchMessageRequests.mockResolvedValue({ incoming: [pendingReq], outgoing: [] });
    mocks.fetchConversationMessages.mockResolvedValue({
      items: [
        {
          id: "m1",
          conversation_id: "c1",
          sender_id: "u2",
          sender: { id: "u2", username: "sam", display_name: "Sam Carter" },
          content: "Must watch!",
          attachments: [
            {
              type: "movie",
              tmdb_id: 299534,
              media_type: "movie",
              title: "Avengers: Endgame",
              detail_path: "/movies/299534",
            },
          ],
          reactions: {},
          created_at: new Date().toISOString(),
        },
      ],
      has_more: false,
    });
    mocks.acceptMessageRequest.mockResolvedValue({
      conversation: { ...pendingReq, request_status: "accepted" },
    });

    render(
      <MemoryRouter initialEntries={["/messages"]}>
        <Routes>
          <Route path="/messages" element={<MessagesPage />} />
          <Route path="/messages/:conversationId" element={<MessagesPage />} />
        </Routes>
      </MemoryRouter>
    );

    // Real sender identity + text alongside attachment + semantic preview
    expect(await screen.findByText("Must watch!")).toBeTruthy();
    expect(screen.getAllByText("Sam Carter").length).toBeGreaterThan(0);
    expect(screen.getByText("Avengers: Endgame")).toBeTruthy();
    expect(screen.getByText("Sent a GIF")).toBeTruthy();

    // Direct Messages should NOT have "+ New Group" button
    expect(screen.queryByText("+ New Group")).toBeNull();

    // Switch to Requests tab and accept incoming request
    fireEvent.click(screen.getByRole("tab", { name: /Requests/i }));
    expect(await screen.findByText("Riley Quinn")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Accept" }));
    await waitFor(() => expect(mocks.acceptMessageRequest).toHaveBeenCalledWith("c2"));

    // Switch to Groups section -> "+ New Group" exists there
    fireEvent.click(screen.getByRole("button", { name: "Groups" }));
    expect(await screen.findByText("+ New Group")).toBeTruthy();

    // Single Communities icon opens unified Communities hub
    fireEvent.click(screen.getByRole("button", { name: "Communities" }));
    expect(await screen.findByText("Discover Communities")).toBeTruthy();
  });

  it("renders ShareMediaModal via portal into document.body and shares movies cleanly", async () => {
    mocks.fetchConversations.mockResolvedValue({
      items: [
        {
          id: "c1",
          conversation_type: "direct",
          request_status: "accepted",
          participants: [
            { id: "u1", username: "alex", display_name: "Alex" },
            { id: "u2", username: "sam", display_name: "Sam" },
          ],
        },
      ],
    });
    mocks.sendChatMessage.mockResolvedValue({ message: { id: "m99" } });

    const onClose = vi.fn();
    render(
      <MemoryRouter>
        <div style={{ transform: "translateY(10px)" }}>
          <ShareMediaModal
            isOpen
            onClose={onClose}
            tmdbId={299534}
            mediaType="movie"
            title="Avengers: Endgame"
            releaseYear="2019"
          />
        </div>
      </MemoryRouter>
    );

    const dialog = await screen.findByRole("dialog", { name: "Share Avengers: Endgame" });
    expect(dialog.parentElement).toBe(document.body);

    fireEvent.change(screen.getByPlaceholderText("YOU HAVE TO WATCH THIS!"), {
      target: { value: "Epic finale" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send in RAID" }));

    await waitFor(() => {
      expect(mocks.sendChatMessage).toHaveBeenCalledWith("c1", {
        content: "Epic finale",
        attachments: [
          expect.objectContaining({
            type: "movie",
            tmdb_id: 299534,
            title: "Avengers: Endgame",
          }),
        ],
      });
    });
    expect(await screen.findByText("Shared to conversation!")).toBeTruthy();
  });

  it("renders Back button in CommunityDiscoveryPanel and R icon in NavigationRail", async () => {
    const { default: CommunityDiscoveryPanel } = await import("./components/chat/CommunityDiscoveryPanel");
    const { default: NavigationRail } = await import("./components/chat/NavigationRail");
    const onBack = vi.fn();

    render(
      <MemoryRouter>
        <NavigationRail activeSection="community" />
        <CommunityDiscoveryPanel mode="create" onBack={onBack} />
      </MemoryRouter>
    );

    expect(screen.getByRole("link", { name: "RAID Home" }).textContent).toBe("R");
    fireEvent.click(screen.getByRole("button", { name: "Back to communities" }));
    expect(onBack).toHaveBeenCalledTimes(1);
  });

  it("allows first message on pending DM for requester, then locks until accepted or declined", async () => {
    const { default: ConversationView } = await import("./components/chat/ConversationView");
    const baseConv = {
      id: "dm-req-1",
      conversation_type: "direct",
      request_status: "pending",
      requester_id: "u1",
      recipient_id: "u2",
      participants: [
        { id: "u1", username: "aarav", display_name: "Aarav" },
        { id: "u2", username: "diya", display_name: "Diya" },
      ],
    };

    const { rerender } = render(
      <MemoryRouter>
        <ConversationView conversation={baseConv} currentUserId="u1" messages={[]} />
      </MemoryRouter>
    );

    expect(screen.getByText(/First-contact message request: send your first message/i)).toBeTruthy();
    expect(screen.getByLabelText("Message input").disabled).toBe(false);

    rerender(
      <MemoryRouter>
        <ConversationView
          conversation={baseConv}
          currentUserId="u1"
          messages={[{ id: "m1", sender_id: "u1", content: "Hi Diya!", attachments: [] }]}
        />
      </MemoryRouter>
    );
    expect(screen.getByText(/Message request pending\. You can send additional messages once accepted/i)).toBeTruthy();
    expect(screen.getByLabelText("Message input").disabled).toBe(true);

    rerender(
      <MemoryRouter>
        <ConversationView
          conversation={{ ...baseConv, request_status: "declined" }}
          currentUserId="u1"
          messages={[{ id: "m1", sender_id: "u1", content: "Hi Diya!", attachments: [] }]}
        />
      </MemoryRouter>
    );
    expect(screen.getByText("This message request was declined.")).toBeTruthy();
    expect(screen.getByLabelText("Message input").disabled).toBe(true);
  });
});
