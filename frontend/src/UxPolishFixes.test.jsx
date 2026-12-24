import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

vi.mock("./api/movieApi", async () => {
  const actual = await vi.importActual("./api/movieApi");
  return {
    ...actual,
    fetchTrending: vi.fn().mockResolvedValue({ data: { results: [], page: 1, total_pages: 1 } }),
    fetchPopularMovies: vi.fn().mockResolvedValue({ data: { results: [], page: 1, total_pages: 1 } }),
    fetchNowPlayingMovies: vi.fn().mockResolvedValue({ data: { results: [], page: 1, total_pages: 1 } }),
    fetchUpcomingMovies: vi.fn().mockResolvedValue({ data: { results: [], page: 1, total_pages: 1 } }),
    fetchCuratedCatalog: vi.fn().mockResolvedValue({ data: { editor_picks: [], talk_of_the_town: [] } }),
    fetchTheatricalSpotlight: vi.fn().mockResolvedValue({ data: { candidates: [], spotlight: null } }),
    fetchMovieGenres: vi.fn().mockResolvedValue({ data: { genres: [{ id: 18, name: "Drama" }] } }),
    fetchTvGenres: vi.fn().mockResolvedValue({ data: { genres: [{ id: 18, name: "Drama" }] } }),
    discoverMovies: vi.fn().mockResolvedValue({
      data: { results: [{ id: 10, title: "RRR", media_type: "movie", popularity: 95 }], page: 1, total_pages: 1 },
    }),
    discoverTv: vi.fn().mockResolvedValue({
      data: { results: [{ id: 20, name: "Mirzapur", media_type: "tv", popularity: 80 }], page: 1, total_pages: 1 },
    }),
    searchIntelligentMovies: vi.fn().mockResolvedValue({
      data: { results: [{ id: 30, title: "Baahubali", media_type: "movie" }], page: 1, total_pages: 1 },
    }),
  };
});

vi.mock("./api/reviewApi", () => ({
  fetchActiveVerdicts: vi.fn().mockResolvedValue({
    data: { verdicts: [{ verdict_id: "v1", name: "Must Watch", emoji: "🔥" }] },
  }),
  fetchMediaReviews: vi.fn().mockResolvedValue({ data: { items: [], total_count: 0 } }),
  createReview: vi.fn(),
  updateReview: vi.fn(),
  deleteReview: vi.fn(),
  likeReview: vi.fn(),
  unlikeReview: vi.fn(),
}));

vi.mock("./api/userApi", () => ({
  checkUsernameAvailability: vi.fn().mockResolvedValue({ data: { available: true, username: "demo" } }),
  updateOwnProfile: vi.fn(),
  updateUsername: vi.fn(),
  updatePrivacySettings: vi.fn(),
  uploadProfilePicture: vi.fn(),
  deleteProfilePicture: vi.fn(),
}));

vi.mock("./api/authApi", () => ({
  loginWithPassword: vi.fn(),
  registerWithPassword: vi.fn(),
  requestPasswordReset: vi.fn(),
  confirmPasswordReset: vi.fn(),
  initGoogleOAuth: vi.fn().mockResolvedValue({ data: { configured: false } }),
  loginWithGoogle: vi.fn(),
}));

const mockSetAuthenticatedUser = vi.fn();
let mockAuthState = {
  user: {
    id: "u1",
    username: "akshith",
    display_name: "Akshith",
    bio: "Movie buff",
    preferred_language: "en",
    preferred_country: "IN",
    onboarding_completed: true,
    role: "user",
  },
  isAuthenticated: true,
  loading: false,
  setAuthenticatedUser: mockSetAuthenticatedUser,
};

vi.mock("./context/AuthContext", () => ({
  useAuth: () => mockAuthState,
  useOptionalAuth: () => mockAuthState,
}));

import { ToastProvider } from "./context/ToastContext";
import DiscoverPage from "./pages/DiscoverPage";
import MovieReviewsSection from "./components/MovieReviewsSection";
import ProfileEditModal from "./components/ProfileEditModal";
import LoginPage from "./pages/LoginPage";
import { discoverMovies, discoverTv, searchIntelligentMovies } from "./api/movieApi";
import { createReview, fetchMediaReviews, updateReview } from "./api/reviewApi";
import { updateOwnProfile } from "./api/userApi";
import { loginWithPassword } from "./api/authApi";

describe("RAID UX Polish: Language Filter, Review Modal Scrolling & Toasts", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    document.body.style.overflow = "";
    mockAuthState = {
      user: {
        id: "u1",
        username: "akshith",
        display_name: "Akshith",
        bio: "Movie buff",
        preferred_language: "en",
        preferred_country: "IN",
        onboarding_completed: true,
        role: "user",
      },
      isAuthenticated: true,
      loading: false,
      setAuthenticatedUser: mockSetAuthenticatedUser,
    };
  });

  afterEach(() => {
    cleanup();
    document.body.style.overflow = "";
  });

  it("renders readable language options and passes with_original_language across Movies, TV Shows, All, search, and reset", async () => {
    render(
      <MemoryRouter>
        <ToastProvider>
          <DiscoverPage />
        </ToastProvider>
      </MemoryRouter>
    );

    const languageSelect = screen.getByLabelText("Filter by language");
    expect(screen.getByRole("option", { name: "All Languages" })).toBeTruthy();
    expect(screen.getByRole("option", { name: "Hindi" })).toBeTruthy();
    expect(screen.getByRole("option", { name: "Telugu" })).toBeTruthy();
    expect(screen.getByRole("option", { name: "Korean" })).toBeTruthy();
    expect(screen.getByRole("option", { name: "Japanese" })).toBeTruthy();

    await screen.findByRole("option", { name: "Drama" });

    // Combine language + genre + min rating in All mode
    fireEvent.change(languageSelect, { target: { value: "te" } });
    fireEvent.change(screen.getByLabelText("Filter by genre"), { target: { value: "18" } });
    fireEvent.change(screen.getByLabelText("Filter by minimum rating"), { target: { value: "7" } });

    await waitFor(() => {
      expect(discoverMovies).toHaveBeenCalledWith(
        expect.objectContaining({
          with_original_language: "te",
          genre_ids: "18",
          min_vote_average: "7",
        }),
        expect.any(Object)
      );
      expect(discoverTv).toHaveBeenCalledWith(
        expect.objectContaining({
          with_original_language: "te",
          genre_ids: "18",
          min_vote_average: "7",
        }),
        expect.any(Object)
      );
    });

    // Switch to TV Shows mode
    fireEvent.click(screen.getByRole("button", { name: "TV Shows" }));
    await waitFor(() => {
      expect(discoverTv).toHaveBeenCalledWith(
        expect.objectContaining({ with_original_language: "te" }),
        expect.any(Object)
      );
    });

    // Search with language filter active
    fireEvent.change(screen.getByLabelText("Search TV shows by title"), {
      target: { value: "Baahubali" },
    });
    await waitFor(() => {
      expect(searchIntelligentMovies).toHaveBeenCalledWith(
        expect.objectContaining({
          query: "Baahubali",
          media_type: "tv",
          with_original_language: "te",
        }),
        expect.any(Object)
      );
    });

    // Clear All resets language back to ""
    fireEvent.click(screen.getByRole("button", { name: "Clear All" }));
    expect(languageSelect.value).toBe("");
  });

  it("locks background scroll, structures scrollable review modal, and shows create/edit success and failure toasts", async () => {
    createReview.mockRejectedValueOnce(new Error("Review service unavailable"));
    createReview.mockResolvedValueOnce({ data: { review: { id: "r1" } } });
    updateReview.mockRejectedValueOnce(new Error("Update failed"));
    updateReview.mockResolvedValueOnce({ data: { review: { id: "r1" } } });

    fetchMediaReviews
      .mockResolvedValueOnce({ data: { items: [], total_count: 0 } })
      .mockResolvedValueOnce({
        data: {
          items: [
            {
              id: "r1",
              user_id: "u1",
              title: "Great",
              body: "Loved the cinematography",
              contains_spoilers: false,
              verdict: { verdict_id: "v1", name: "Must Watch", emoji: "🔥" },
              author: { id: "u1", username: "akshith", display_name: "Akshith" },
              likes_count: 0,
              comments_count: 0,
            },
          ],
          total_count: 1,
        },
      })
      .mockResolvedValueOnce({
        data: {
          items: [
            {
              id: "r1",
              user_id: "u1",
              title: "Great",
              body: "Updated body text",
              contains_spoilers: false,
              verdict: { verdict_id: "v1", name: "Must Watch", emoji: "🔥" },
              author: { id: "u1", username: "akshith", display_name: "Akshith" },
              likes_count: 0,
              comments_count: 0,
            },
          ],
          total_count: 1,
        },
      });

    render(
      <MemoryRouter>
        <ToastProvider>
          <MovieReviewsSection tmdbId={1170608} mediaType="movie" movieTitle="Test Movie" />
        </ToastProvider>
      </MemoryRouter>
    );

    const writeBtn = await screen.findByRole("button", { name: "Write a Review" });
    fireEvent.click(writeBtn);

    const inlineForm = await screen.findByTestId("inline-review-form");
    expect(document.body.style.overflow).not.toBe("hidden");
    expect(inlineForm.querySelector(".cm-inline-review-actions")).not.toBeNull();

    const textarea = screen.getByPlaceholderText("Share what worked, what didn't, and who it's for...");
    fireEvent.change(textarea, { target: { value: "Loved the cinematography" } });

    // Failure keeps inline form open and preserves text
    fireEvent.click(screen.getByRole("button", { name: "Publish Review" }));
    await waitFor(() => {
      expect(screen.getAllByText("Review service unavailable").length).toBeGreaterThan(0);
    });
    expect(screen.getByTestId("inline-review-form")).toBeTruthy();
    expect(textarea.value).toBe("Loved the cinematography");

    // Success closes inline form, refreshes reviews, and shows publish toast
    fireEvent.click(screen.getByRole("button", { name: "Publish Review" }));
    await waitFor(() => {
      expect(screen.queryByTestId("inline-review-form")).toBeNull();
      expect(screen.getByText("Review published!")).toBeTruthy();
    });
    expect(document.body.style.overflow).toBe("");

    // Edit flow: failure preserves text, success shows update toast
    const editBtn = await screen.findByRole("button", { name: "Edit Your Review" });
    fireEvent.click(editBtn);
    const editTextarea = await screen.findByPlaceholderText(
      "Share what worked, what didn't, and who it's for..."
    );
    fireEvent.change(editTextarea, { target: { value: "Updated body text" } });

    fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));
    await waitFor(() => {
      expect(screen.getAllByText("Update failed").length).toBeGreaterThan(0);
    });
    expect(editTextarea.value).toBe("Updated body text");

    fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: "Review editor" })).toBeNull();
      expect(screen.getByText("Review updated!")).toBeTruthy();
    });
  });

  it("shows profile save success and failure toasts while preserving unsaved input on error", async () => {
    updateOwnProfile.mockRejectedValueOnce(new Error("Profile save failed"));
    updateOwnProfile.mockResolvedValueOnce({
      data: {
        user: {
          ...mockAuthState.user,
          display_name: "Akshith G",
        },
      },
    });

    render(
      <MemoryRouter>
        <ToastProvider>
          <ProfileEditModal open={true} onClose={vi.fn()} />
        </ToastProvider>
      </MemoryRouter>
    );

    const displayNameInput = screen.getByDisplayValue("Akshith");
    fireEvent.change(displayNameInput, { target: { value: "Akshith G" } });

    fireEvent.click(screen.getByRole("button", { name: "Save Profile" }));
    await waitFor(() => {
      expect(screen.getAllByText("Profile save failed").length).toBeGreaterThan(0);
    });
    expect(displayNameInput.value).toBe("Akshith G");

    fireEvent.click(screen.getByRole("button", { name: "Save Profile" }));
    await waitFor(() => {
      expect(screen.getByText("Profile updated!")).toBeTruthy();
      expect(mockSetAuthenticatedUser).toHaveBeenCalledWith(
        expect.objectContaining({ display_name: "Akshith G" })
      );
    });
  });

  it("portals ProfileEditModal to document.body, locks background scroll, and renders header + body", () => {
    const { container, unmount } = render(
      <MemoryRouter>
        <ToastProvider>
          <div data-testid="transformed-parent" style={{ transform: "translateY(0)" }}>
            <ProfileEditModal open={true} onClose={vi.fn()} />
          </div>
        </ToastProvider>
      </MemoryRouter>
    );

    const parent = screen.getByTestId("transformed-parent");
    expect(parent.querySelector(".modal-backdrop")).toBeNull();
    expect(container.querySelector(".modal-backdrop")).toBeNull();

    const backdrop = document.body.querySelector(".modal-backdrop");
    expect(backdrop).not.toBeNull();
    expect(backdrop.parentElement).toBe(document.body);
    expect(document.documentElement.style.overflow).toBe("hidden");
    expect(document.body.style.overflow).toBe("hidden");
    expect(document.body.style.position).toBe("fixed");

    const panel = backdrop.querySelector(".profile-edit-modal");
    const header = backdrop.querySelector(".profile-edit-modal-header");
    const body = backdrop.querySelector(".profile-edit-modal-body");
    expect(panel).not.toBeNull();
    expect(header).not.toBeNull();
    expect(body).not.toBeNull();
    expect(body.contains(screen.getByRole("button", { name: "Save Profile" }))).toBe(true);
    expect(body.contains(screen.getByRole("button", { name: "Save Privacy" }))).toBe(true);

    unmount();
    expect(document.documentElement.style.overflow).toBe("");
    expect(document.body.style.position).toBe("");
  });

  it("shows single login success toast after confirmed auth and error toast on failure", async () => {
    mockAuthState = {
      ...mockAuthState,
      user: null,
      isAuthenticated: false,
    };

    loginWithPassword.mockRejectedValueOnce(new Error("Invalid credentials"));
    loginWithPassword.mockResolvedValueOnce({
      data: {
        user: {
          id: "u1",
          username: "akshith",
          onboarding_completed: true,
          role: "user",
        },
        csrf_token: "secret-csrf-should-not-toast",
      },
    });

    render(
      <MemoryRouter initialEntries={["/login"]}>
        <ToastProvider>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/profile" element={<div>Profile Destination</div>} />
          </Routes>
        </ToastProvider>
      </MemoryRouter>
    );

    fireEvent.change(screen.getByLabelText(/Username or Email/i), {
      target: { value: "akshith" },
    });
    fireEvent.change(screen.getByLabelText(/^Password/i), {
      target: { value: "wrongpass" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Sign In" }));
    await waitFor(() => {
      expect(screen.getAllByText("Invalid credentials").length).toBeGreaterThan(0);
    });
    expect(screen.queryByText("Signed in successfully.")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Sign In" }));
    await waitFor(() => {
      expect(screen.getByText("Profile Destination")).toBeTruthy();
    });

    const successToasts = screen.getAllByText("Signed in successfully.");
    expect(successToasts).toHaveLength(1);
    expect(document.body.textContent).not.toContain("secret-csrf-should-not-toast");
  });
});
