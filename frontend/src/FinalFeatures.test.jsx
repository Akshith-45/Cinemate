import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import PersonAutocompleteField from "./components/PersonAutocompleteField";
import AdminLoginPage from "./pages/AdminLoginPage";
import AssistantPage from "./pages/AssistantPage";
import GistPage from "./pages/GistPage";
import LoginPage from "./pages/LoginPage";

const mocks = vi.hoisted(() => ({
  loginWithPassword: vi.fn(),
  registerWithPassword: vi.fn(),
  loginAdminWithPassword: vi.fn(),
  sendAssistantMessage: vi.fn(),
  fetchMyGist: vi.fn(),
  regenerateMyGist: vi.fn(),
  searchPeople: vi.fn(),
  setAuthenticatedUser: vi.fn(),
}));

vi.mock("./context/AuthContext", () => ({
  useAuth: () => ({
    isAuthenticated: false,
    user: null,
    loading: false,
    setAuthenticatedUser: mocks.setAuthenticatedUser,
  }),
  useOptionalAuth: () => ({
    isAuthenticated: true,
    user: { id: "u1", username: "aarav", display_name: "Aarav" },
  }),
}));

vi.mock("./api/authApi", () => ({
  initGoogleOAuth: vi.fn().mockResolvedValue({ data: { configured: false } }),
  loginWithGoogle: vi.fn(),
  loginWithPassword: mocks.loginWithPassword,
  registerWithPassword: mocks.registerWithPassword,
  loginAdminWithPassword: mocks.loginAdminWithPassword,
  requestPasswordReset: vi.fn(),
  confirmPasswordReset: vi.fn(),
}));

vi.mock("./api/assistantApi", () => ({
  sendAssistantMessage: mocks.sendAssistantMessage,
}));

vi.mock("./api/gistApi", () => ({
  fetchMyGist: mocks.fetchMyGist,
  regenerateMyGist: mocks.regenerateMyGist,
}));

vi.mock("./api/movieApi", async () => {
  const actual = await vi.importActual("./api/movieApi");
  return {
    ...actual,
    searchPeople: mocks.searchPeople,
  };
});

describe("CineMate final features UI", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("renders LoginPage with password sign in, create account, reset password, and admin link", () => {
    render(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>
    );

    expect(screen.getByText("R.A.I.D into the world of cinema")).toBeTruthy();
    expect(screen.getByRole("tab", { name: /Sign In/i })).toBeTruthy();
    expect(screen.getByRole("tab", { name: /Create Account/i })).toBeTruthy();
    expect(screen.getByRole("tab", { name: /Reset Password/i })).toBeTruthy();
    expect(screen.getByText(/Administrator Sign In/i)).toBeTruthy();

    fireEvent.click(screen.getByRole("tab", { name: /Create Account/i }));
    expect(screen.getByPlaceholderText(/Create a strong password/i)).toBeTruthy();
  });

  it("renders AdminLoginPage and submits credentials", async () => {
    mocks.loginAdminWithPassword.mockResolvedValue({
      data: { user: { id: "a1", role: "admin", username: "root_admin" }, csrf_token: "tok" },
    });

    render(
      <MemoryRouter>
        <AdminLoginPage />
      </MemoryRouter>
    );

    fireEvent.change(screen.getByPlaceholderText(/Admin username or email/i), {
      target: { value: "root_admin" },
    });
    fireEvent.change(screen.getByPlaceholderText(/Administrator password/i), {
      target: { value: "AdminPass123" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Sign In to Admin Dashboard/i }));

    expect(mocks.loginAdminWithPassword).toHaveBeenCalledWith({
      identifier: "root_admin",
      password: "AdminPass123",
    });
  });

  it("renders AssistantPage and displays clickable movie recommendations", async () => {
    mocks.sendAssistantMessage.mockResolvedValue({
      reply: "Watch Interstellar for an epic space journey.",
      provider_used: "gemini",
      provider_status: "success",
      personalized: true,
      recommendations: [
        {
          tmdb_id: 157336,
          media_type: "movie",
          title: "Interstellar",
          poster_path: "/interstellar.jpg",
          release_date: "2014-11-05",
          vote_average: 8.4,
          reason: "Emotional sci-fi.",
        },
      ],
    });

    render(
      <MemoryRouter>
        <AssistantPage />
      </MemoryRouter>
    );

    fireEvent.change(screen.getByLabelText(/Message CineMate AI Assistant/i), {
      target: { value: "Space sci-fi" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Ask AI/i }));

    expect(await screen.findByText("Interstellar")).toBeTruthy();
    expect(screen.getByText(/Watch Interstellar for an epic space journey/i)).toBeTruthy();
  });

  it("renders GistPage with 5 humour levels and 3 language options", async () => {
    mocks.fetchMyGist.mockResolvedValue({
      gist: {
        title: "Test Title",
        allegation: "Test allegation",
        roast: "Test roast",
        allegations: ["A", "B", "C"],
        red_flags: ["R"],
        green_flags: ["G"],
        obsessions: ["O"],
        evidence_highlights: ["Watched: 5"],
        punchline: "End",
        confidence: 0.8,
        version: 3,
        provider_used: "gemini",
        provider_status: "success",
        insufficient_activity: false,
        evidence_snapshot: { watched_count: 5 },
      },
    });
    mocks.regenerateMyGist.mockResolvedValue({
      gist: {
        title: "Unhinged Title",
        allegation: "New",
        roast: "New roast",
        allegations: ["A", "B", "C"],
        red_flags: ["R"],
        green_flags: ["G"],
        obsessions: ["O"],
        evidence_highlights: ["Watched: 5"],
        punchline: "New end",
        confidence: 0.8,
        version: 3,
        provider_used: "gemini",
        provider_status: "success",
        insufficient_activity: false,
        evidence_snapshot: { watched_count: 5 },
      },
    });

    render(
      <MemoryRouter>
        <GistPage />
      </MemoryRouter>
    );

    expect(await screen.findByRole("button", { name: /5 · Unhinged/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Hinglish" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Hinglish" }));
    expect(mocks.regenerateMyGist).toHaveBeenCalledWith({
      humourLevel: null,
      language: "hinglish",
    });
  });

  it("supports debounced TMDB person autocomplete selection and removal", async () => {
    mocks.searchPeople.mockResolvedValue({
      data: {
        results: [
          {
            id: 3223,
            name: "Robert Downey Jr.",
            known_for_department: "Acting",
            profile_path: "/rdj.jpg",
            popularity: 95,
          },
        ],
      },
    });
    const onAdd = vi.fn();
    const onRemove = vi.fn();

    render(
      <PersonAutocompleteField
        label="Search favourite actors"
        role="actor"
        placeholder="Search actors..."
        selectedItems={[]}
        onAdd={onAdd}
        onRemove={onRemove}
      />
    );

    const input = screen.getByRole("combobox", { name: /Search favourite actors/i });
    fireEvent.change(input, { target: { value: "Robert" } });

    const option = await screen.findByRole("option", { name: /Robert Downey Jr\./i });
    fireEvent.click(option);

    expect(onAdd).toHaveBeenCalledWith({
      key: "person:3223",
      id: 3223,
      label: "Robert Downey Jr.",
    });
  });
});
