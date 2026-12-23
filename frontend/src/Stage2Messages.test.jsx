import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import MessagesPage from "./pages/MessagesPage";

const mocks = vi.hoisted(() => ({
  fetchConversations: vi.fn(),
  createOrGetDirectConversation: vi.fn(),
  createGroupConversation: vi.fn(),
  fetchConversationMessages: vi.fn(),
  sendChatMessage: vi.fn(),
  editChatMessage: vi.fn(),
  deleteChatMessage: vi.fn(),
  toggleMessageReaction: vi.fn(),
  markConversationRead: vi.fn(),
  sendTypingIndicator: vi.fn(),
  addGroupMembers: vi.fn(),
  removeGroupMember: vi.fn(),
  searchUsers: vi.fn(),
  fetchUserFollowing: vi.fn(),
}));

vi.mock("./api/chatApi", () => ({
  fetchConversations: mocks.fetchConversations,
  createOrGetDirectConversation: mocks.createOrGetDirectConversation,
  createGroupConversation: mocks.createGroupConversation,
  fetchConversationMessages: mocks.fetchConversationMessages,
  sendChatMessage: mocks.sendChatMessage,
  editChatMessage: mocks.editChatMessage,
  deleteChatMessage: mocks.deleteChatMessage,
  toggleMessageReaction: mocks.toggleMessageReaction,
  markConversationRead: mocks.markConversationRead,
  sendTypingIndicator: mocks.sendTypingIndicator,
  addGroupMembers: mocks.addGroupMembers,
  removeGroupMember: mocks.removeGroupMember,
  buildChatEventsUrl: ({ sinceId } = {}) =>
    `/api/chat/events${sinceId ? `?since_id=${sinceId}` : ""}`,
}));

vi.mock("./api/socialApi", () => ({
  searchUsers: mocks.searchUsers,
  fetchUserFollowing: mocks.fetchUserFollowing,
}));

vi.mock("./api/communityApi", () => ({
  fetchJoinedCommunities: vi.fn().mockResolvedValue({ items: [] }),
  fetchCommunityDetails: vi.fn(),
}));

vi.mock("./context/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "u1", username: "alex", display_name: "Alex" },
    isAuthenticated: true,
  }),
}));

class MockEventSource {
  static instances = [];
  constructor(url) {
    this.url = url;
    this.listeners = {};
    this.closed = false;
    MockEventSource.instances.push(this);
  }
  addEventListener(name, cb) {
    this.listeners[name] = cb;
  }
  emit(name, payload, lastEventId = "ev-1") {
    if (this.listeners[name]) {
      this.listeners[name]({
        data: JSON.stringify(payload),
        lastEventId,
      });
    }
  }
  close() {
    this.closed = true;
  }
}

describe("Stage 2 Direct Messaging UI & Interactions", () => {
  beforeEach(() => {
    MockEventSource.instances = [];
    window.EventSource = MockEventSource;
    Object.values(mocks).forEach((fn) => fn.mockReset());
    mocks.fetchUserFollowing.mockResolvedValue({
      items: [{ id: "u2", username: "sam", display_name: "Sam" }],
    });
    mocks.markConversationRead.mockResolvedValue({});
    mocks.sendTypingIndicator.mockResolvedValue({});
  });

  afterEach(() => {
    cleanup();
    delete window.EventSource;
  });

  it("renders conversations, messages, compact attachments, pagination, reactions, edit, delete, and SSE updates", async () => {
    const conv1 = {
      id: "c1",
      conversation_type: "direct",
      participant_ids: ["u1", "u2"],
      participants: [
        { id: "u1", username: "alex", display_name: "Alex", online: true },
        { id: "u2", username: "sam", display_name: "Sam", online: true },
      ],
      last_message: { preview: "Watch Interstellar", message_type: "text" },
      unread_count: 2,
    };

    mocks.fetchConversations.mockResolvedValue({ items: [conv1] });
    mocks.fetchConversationMessages
      .mockResolvedValueOnce({
        items: [
          {
            id: "m1",
            conversation_id: "c1",
            sender_id: "u2",
            sender: { id: "u2", username: "sam", display_name: "Sam" },
            content: "YOU HAVE TO WATCH THIS BRO",
            attachments: [
              {
                type: "movie",
                tmdb_id: 157336,
                media_type: "movie",
                title: "Interstellar",
                poster_path: "/poster.jpg",
                release_year: "2014",
                genres: ["Sci-Fi"],
                detail_path: "/movies/157336",
              },
            ],
            reactions: {},
            created_at: "2026-12-22T12:00:00Z",
          },
        ],
        has_more: true,
        next_cursor: "m1",
      })
      .mockResolvedValueOnce({
        items: [
          {
            id: "m0",
            conversation_id: "c1",
            sender_id: "u2",
            sender: { id: "u2", username: "sam", display_name: "Sam" },
            content: "Older message",
            attachments: [],
            reactions: {},
            created_at: "2026-12-22T11:55:00Z",
          },
        ],
        has_more: false,
        next_cursor: null,
      });

    mocks.sendChatMessage.mockResolvedValueOnce({
      message: {
        id: "m2",
        conversation_id: "c1",
        sender_id: "u1",
        sender: { id: "u1", username: "alex", display_name: "Alex" },
        content: "Adding to watchlist!",
        attachments: [],
        reply_to_id: "m1",
        reactions: {},
        created_at: "2026-12-22T12:01:00Z",
      },
    });
    mocks.toggleMessageReaction.mockResolvedValueOnce({
      message: {
        id: "m1",
        conversation_id: "c1",
        sender_id: "u2",
        sender: { id: "u2", username: "sam", display_name: "Sam" },
        content: "YOU HAVE TO WATCH THIS BRO",
        attachments: [],
        reactions: { "🔥": ["u1"] },
        created_at: "2026-12-22T12:00:00Z",
      },
    });
    mocks.editChatMessage.mockResolvedValueOnce({
      message: {
        id: "m2",
        conversation_id: "c1",
        sender_id: "u1",
        sender: { id: "u1", username: "alex", display_name: "Alex" },
        content: "Already watched it!",
        attachments: [],
        is_edited: true,
        reactions: {},
        created_at: "2026-12-22T12:01:00Z",
      },
    });
    mocks.deleteChatMessage.mockResolvedValueOnce({
      message: {
        id: "m2",
        conversation_id: "c1",
        sender_id: "u1",
        is_deleted: true,
        content: "",
        attachments: [],
        reactions: {},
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

    // Conversation & compact movie attachment render
    expect(await screen.findByText("YOU HAVE TO WATCH THIS BRO", {}, { timeout: 4000 })).toBeTruthy();
    expect(screen.getByText("Interstellar")).toBeTruthy();
    expect(screen.getByText("2014 · Sci-Fi · Movie")).toBeTruthy();

    // Load older messages pagination
    fireEvent.click(screen.getByRole("button", { name: "Load older messages" }));
    expect(await screen.findByText("Older message")).toBeTruthy();

    // Reply + Send optimistic message
    fireEvent.click(screen.getAllByRole("button", { name: "Reply to message" })[1]);
    expect(screen.getByText(/Replying to: YOU HAVE TO WATCH THIS BRO/i)).toBeTruthy();

    const msgInput = screen.getByLabelText("Message input");
    fireEvent.change(msgInput, { target: { value: "Adding to watchlist!" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByText("Adding to watchlist!")).toBeTruthy();

    // Reaction toggle
    fireEvent.click(screen.getAllByRole("button", { name: "Add reaction" })[1]);
    fireEvent.click(screen.getByText("🔥"));
    expect(await screen.findByRole("button", { name: /React 🔥 \(1\)/i })).toBeTruthy();

    // Edit own message
    fireEvent.click(screen.getByRole("button", { name: "Edit message" }));
    fireEvent.change(screen.getByLabelText("Message input"), { target: { value: "Already watched it!" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Already watched it!")).toBeTruthy();

    // Delete own message with confirmation
    fireEvent.click(screen.getByRole("button", { name: "Delete message" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm Delete" }));
    expect(await screen.findByText("This message was deleted.")).toBeTruthy();

    // SSE incoming message & typing indicator
    const es = MockEventSource.instances[0];
    expect(es).toBeTruthy();
    act(() => {
      es.emit(
        "typing.start",
        { id: "ev-t1", conversation_id: "c1", payload: { user_id: "u2", is_typing: true } },
        "ev-t1"
      );
    });
    expect(screen.getByText(/Sam is typing/i)).toBeTruthy();

    act(() => {
      es.emit(
        "message.created",
        {
          id: "ev-m3",
          conversation_id: "c1",
          payload: {
            message: {
              id: "m3",
              conversation_id: "c1",
              sender_id: "u2",
              sender: { id: "u2", username: "sam", display_name: "Sam" },
              content: "Realtime hello!",
              attachments: [],
              reactions: {},
              created_at: "2026-12-22T12:02:00Z",
            },
          },
        },
        "ev-m3"
      );
    });
    const matches = await screen.findAllByText("Realtime hello!");
    expect(matches.length).toBe(2);
  });

  it("supports user search DM creation and group conversation creation", async () => {
    mocks.fetchConversations.mockResolvedValue({ items: [] });
    mocks.searchUsers.mockResolvedValue({
      items: [{ id: "u3", username: "roopa", display_name: "Roopa" }],
    });
    mocks.createOrGetDirectConversation.mockResolvedValue({
      conversation: {
        id: "c-dm",
        conversation_type: "direct",
        participant_ids: ["u1", "u3"],
        participants: [
          { id: "u1", username: "alex", display_name: "Alex" },
          { id: "u3", username: "roopa", display_name: "Roopa" },
        ],
        unread_count: 0,
      },
      created: true,
    });
    mocks.createGroupConversation.mockResolvedValue({
      conversation: {
        id: "c-grp",
        conversation_type: "group",
        group_name: "Nolan Fans",
        creator_id: "u1",
        my_role: "owner",
        participant_ids: ["u1", "u2"],
        participants: [
          { id: "u1", username: "alex", display_name: "Alex" },
          { id: "u2", username: "sam", display_name: "Sam" },
        ],
        unread_count: 0,
      },
    });
    mocks.fetchConversationMessages.mockResolvedValue({ items: [], has_more: false });

    render(
      <MemoryRouter initialEntries={["/messages"]}>
        <Routes>
          <Route path="/messages" element={<MessagesPage />} />
          <Route path="/messages/:conversationId" element={<MessagesPage />} />
        </Routes>
      </MemoryRouter>
    );

    // Search user and start DM
    fireEvent.change(screen.getByLabelText("Search RAID users"), { target: { value: "roopa" } });
    expect(await screen.findByText("Roopa")).toBeTruthy();
    fireEvent.click(screen.getByText("Roopa"));

    await waitFor(() => {
      expect(mocks.createOrGetDirectConversation).toHaveBeenCalledWith("u3");
    });

    // Switch to Groups tab and create group conversation
    fireEvent.click(screen.getByRole("button", { name: "Groups" }));
    fireEvent.click(screen.getByRole("button", { name: "+ New Group" }));
    fireEvent.change(screen.getByLabelText("Group name"), { target: { value: "Nolan Fans" } });
    fireEvent.click(await screen.findByLabelText("Sam"));
    fireEvent.click(screen.getByRole("button", { name: "Create Group" }));

    await waitFor(() => {
      expect(mocks.createGroupConversation).toHaveBeenCalledWith({
        groupName: "Nolan Fans",
        groupIcon: null,
        participantIds: ["u2"],
      });
    });
    expect(await screen.findByRole("heading", { name: "Nolan Fans" })).toBeTruthy();
  });

  it("supports zero-conversation empty state CTA, + New Message focus, and /messages?to= deep link", async () => {
    mocks.fetchConversations.mockResolvedValue({ items: [] });
    mocks.fetchUserFollowing.mockResolvedValue({ items: [] });
    mocks.searchUsers.mockResolvedValue({ items: [] });
    mocks.createOrGetDirectConversation.mockResolvedValue({
      conversation: {
        id: "dm-to-u3",
        conversation_type: "direct",
        request_status: "pending",
        requester_id: "u1",
        recipient_id: "u3",
        participants: [
          { id: "u1", username: "aarav", display_name: "Aarav" },
          { id: "u3", username: "roopa", display_name: "Roopa" },
        ],
      },
    });
    mocks.fetchConversationMessages.mockResolvedValue({ items: [], has_more: false });

    render(
      <MemoryRouter initialEntries={["/messages?to=u3"]}>
        <Routes>
          <Route path="/messages" element={<MessagesPage />} />
          <Route path="/messages/:conversationId" element={<MessagesPage />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(mocks.createOrGetDirectConversation).toHaveBeenCalledWith("u3");
    });
    expect(screen.getByRole("button", { name: "+ New Message" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Start a conversation" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "+ New Message" }));
    expect(document.activeElement).toBe(screen.getByLabelText("Search RAID users"));
  });
});
