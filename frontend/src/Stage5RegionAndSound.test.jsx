import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import OpeningSoundController, {
  resetOpeningSoundSessionForTests,
} from "./components/OpeningSoundController";
import OnboardingPage from "./pages/OnboardingPage";
import MovieDetailsPage from "./pages/MovieDetailsPage";
import AdminDashboardPage from "./pages/AdminDashboardPage";

const mockUseAuth = vi.fn();
vi.mock("./context/AuthContext", () => ({
  useAuth: () => mockUseAuth(),
}));

const mockApiRequest = vi.fn();
vi.mock("./api/client", () => ({
  apiRequest: (...args) => mockApiRequest(...args),
}));

const mockPlayOpeningSound = vi.fn();
vi.mock("./utils/openingSound", async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    playOpeningSound: (...args) => mockPlayOpeningSound(...args),
  };
});

const mockFetchPreferences = vi.fn();
vi.mock("./api/preferenceApi", () => ({
  fetchPreferences: (...args) => mockFetchPreferences(...args),
}));

vi.mock("./api/userApi", () => ({
  checkUsernameAvailability: vi.fn().mockResolvedValue({ data: { available: true } }),
  updateOwnProfile: vi.fn().mockResolvedValue({ data: { user: {} } }),
}));

vi.mock("./components/PreferenceEditor", () => ({
  default: () => <div>Preference Editor</div>,
}));

const mockFetchMovieWatchProviders = vi.fn();
vi.mock("./api/movieApi", () => ({
  fetchMovieDetails: vi.fn().mockResolvedValue({
    id: 550,
    title: "Fight Club",
    release_date: "1999-10-15",
    genres: [{ id: 18, name: "Drama" }],
    overview: "Test overview",
    runtime: 139,
  }),
  fetchMovieCredits: vi.fn().mockResolvedValue({ cast: [], crew: [] }),
  fetchMovieVideos: vi.fn().mockResolvedValue({ results: [] }),
  fetchMovieWatchProviders: (...args) => mockFetchMovieWatchProviders(...args),
  fetchSimilarMovies: vi.fn().mockResolvedValue({ results: [] }),
  fetchIntelligentSimilar: vi.fn().mockResolvedValue({ results: [] }),
  peekIntelligentSimilar: vi.fn().mockReturnValue(null),
  fetchTvDetails: vi.fn().mockResolvedValue({}),
  fetchTvWatchProviders: vi.fn().mockResolvedValue({ country: "IN", flatrate: [], rent: [], buy: [] }),
  getTmdbImageUrl: vi.fn((path) => (path ? `https://image.tmdb.org/t/p/w500${path}` : "")),
  resolveProviderLogoUrl: vi.fn(() => ""),
}));

vi.mock("./components/MovieActivityControls", () => ({ default: () => <div /> }));
vi.mock("./components/MovieReviewsSection", () => ({ default: () => <div /> }));
vi.mock("./components/MovieSection", () => ({ default: () => <div /> }));
vi.mock("./components/AddToCollectionModal", () => ({ default: () => null }));
vi.mock("./components/ShareMediaModal", () => ({ default: () => null }));

const mockFetchAdminSettings = vi.fn();
const mockUpdateAdminSettings = vi.fn();
const mockDeleteAdminOpeningSoundCustom = vi.fn();
vi.mock("./api/adminApi", () => ({
  fetchAdminOverview: vi.fn().mockResolvedValue({ totals: {} }),
  fetchAdminUsers: vi.fn().mockResolvedValue({ items: [], total: 0 }),
  fetchAdminUserDetail: vi.fn().mockResolvedValue({ user: null }),
  updateAdminUserRole: vi.fn().mockResolvedValue({}),
  suspendAdminUser: vi.fn().mockResolvedValue({}),
  restoreAdminUser: vi.fn().mockResolvedValue({}),
  fetchAdminFeaturedCatalog: vi.fn().mockResolvedValue({ editors_picks: [], talk_of_the_town: [] }),
  updateAdminFeaturedCatalog: vi.fn().mockResolvedValue({}),
  inspectAdminCatalogItem: vi.fn().mockResolvedValue({ item: null }),
  fetchAdminQuizzes: vi.fn().mockResolvedValue({ items: [] }),
  fetchModerationReports: vi.fn().mockResolvedValue({ items: [] }),
  resolveModerationReport: vi.fn().mockResolvedValue({}),
  fetchPendingQuizQuestions: vi.fn().mockResolvedValue({ items: [] }),
  reviewQuizQuestion: vi.fn().mockResolvedValue({}),
  fetchAdminAiStatus: vi.fn().mockResolvedValue({
    ai: {
      primary_provider: "gemini",
      fallback_provider: "groq",
      tasks: { fallback_count: 0 },
      providers: {
        gemini: { status: "healthy", requests: 1, successes: 1, failures: 0, avg_latency_ms: 120 },
        groq: { status: "healthy", requests: 0, successes: 0, failures: 0, avg_latency_ms: null },
      },
    },
  }),
  updateAdminAiConfig: vi.fn().mockResolvedValue({}),
  runAdminAiHealthCheck: vi.fn().mockResolvedValue({}),
  triggerAdminQuizBatch: vi.fn().mockResolvedValue({}),
  fetchAdminSettings: (...args) => mockFetchAdminSettings(...args),
  updateAdminSettings: (...args) => mockUpdateAdminSettings(...args),
  uploadAdminOpeningSound: vi.fn().mockResolvedValue({ settings: {} }),
  deleteAdminOpeningSoundCustom: (...args) => mockDeleteAdminOpeningSoundCustom(...args),
  fetchAdminAuditLogs: vi.fn().mockResolvedValue({ items: [] }),
}));

describe("Stage 5: India Default Region & Admin Opening Sound", () => {
  afterEach(() => {
    cleanup();
  });

  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
    resetOpeningSoundSessionForTests();
    mockFetchPreferences.mockResolvedValue({ has_explicit_preferences: false });
    mockFetchMovieWatchProviders.mockResolvedValue({
      country: "IN",
      flatrate: [],
      rent: [],
      buy: [],
      free: [],
      ads: [],
    });
    mockPlayOpeningSound.mockResolvedValue({ played: true, blocked: false });
  });

  it("defaults OnboardingPage country to IN for new users and preserves existing GB preference", () => {
    mockUseAuth.mockReturnValue({
      user: { id: "u1", username: "newuser", display_name: "New User", onboarding_completed: false },
      setAuthenticatedUser: vi.fn(),
    });

    const { unmount } = render(
      <MemoryRouter>
        <OnboardingPage />
      </MemoryRouter>
    );
    const countryInput = screen.getByLabelText(/Country/i);
    expect(countryInput.value).toBe("IN");
    unmount();

    mockUseAuth.mockReturnValue({
      user: {
        id: "u2",
        username: "gbuser",
        display_name: "GB User",
        preferred_country: "GB",
        onboarding_completed: false,
      },
      setAuthenticatedUser: vi.fn(),
    });

    render(
      <MemoryRouter>
        <OnboardingPage />
      </MemoryRouter>
    );
    expect(screen.getByLabelText(/Country/i).value).toBe("GB");
  });

  it("uses IN default watch-provider region for new users and allows manual region switching", async () => {
    mockUseAuth.mockReturnValue({
      user: { id: "u1", username: "induser" },
    });

    render(
      <MemoryRouter initialEntries={["/movies/550"]}>
        <Routes>
          <Route path="/movies/:tmdbId" element={<MovieDetailsPage />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(mockFetchMovieWatchProviders).toHaveBeenCalledWith(
        "550",
        { country: "IN" },
        expect.any(Object)
      );
    });

    const regionSelect = await screen.findByLabelText("Select country for streaming availability");
    fireEvent.change(regionSelect, { target: { value: "GB" } });

    await waitFor(() => {
      expect(mockFetchMovieWatchProviders).toHaveBeenCalledWith(
        "550",
        { country: "GB" },
        expect.any(Object)
      );
    });
  });

  it("plays opening sound once per session, handles autoplay block, and persists mute preference", async () => {
    mockApiRequest.mockResolvedValue({
      data: {
        opening_sound: {
          enabled: true,
          preset: "cinematic_chime",
          custom_audio_url: "",
        },
      },
    });

    const { rerender } = render(<OpeningSoundController />);

    await waitFor(() => {
      expect(mockPlayOpeningSound).toHaveBeenCalledTimes(1);
    });

    // Rerendering does not replay within the same session
    rerender(<OpeningSoundController />);
    expect(mockPlayOpeningSound).toHaveBeenCalledTimes(1);

    // Mute toggle persists to localStorage
    const muteBtn = await screen.findByRole("button", { name: /Mute opening sound/i });
    fireEvent.click(muteBtn);
    expect(window.localStorage.getItem("cinemate_opening_sound_muted")).toBe("true");

    // Autoplay blocked fallback plays on first user interaction
    resetOpeningSoundSessionForTests();
    window.localStorage.setItem("cinemate_opening_sound_muted", "false");
    mockPlayOpeningSound.mockReset();
    mockPlayOpeningSound
      .mockResolvedValueOnce({ played: false, blocked: true })
      .mockResolvedValueOnce({ played: true, blocked: false });

    render(<OpeningSoundController />);
    await waitFor(() => {
      expect(mockPlayOpeningSound).toHaveBeenCalledTimes(1);
    });
    fireEvent.pointerDown(window);
    await waitFor(() => {
      expect(mockPlayOpeningSound).toHaveBeenCalledTimes(2);
    });
  });

  it("allows admins to configure, preview, and save opening sound settings", async () => {
    mockUseAuth.mockReturnValue({
      user: { id: "admin1", username: "cinemate_admin", role: "admin" },
    });
    mockFetchAdminSettings.mockResolvedValue({
      settings: {
        registration_enabled: true,
        maintenance_mode: false,
        opening_sound_enabled: true,
        opening_sound_preset: "cinematic_chime",
        opening_sound_custom_url: "https://res.cloudinary.com/demo/video/upload/v1/raid/opening-sounds/intro.wav",
        opening_sound_custom_name: "intro.wav",
        opening_sound_volume: 0.65,
        supported_sound_presets: [
          { id: "cinematic_chime", label: "Cinematic Chime" },
          { id: "theater_curtain", label: "Theater Curtain" },
        ],
      },
    });
    mockUpdateAdminSettings.mockResolvedValue({
      settings: {
        registration_enabled: true,
        maintenance_mode: false,
        opening_sound_enabled: true,
        opening_sound_preset: "theater_curtain",
        opening_sound_custom_url: "https://res.cloudinary.com/demo/video/upload/v1/raid/opening-sounds/intro.wav",
        opening_sound_custom_name: "intro.wav",
        opening_sound_volume: 0.8,
      },
    });
    mockDeleteAdminOpeningSoundCustom.mockResolvedValue({
      settings: {
        registration_enabled: true,
        maintenance_mode: false,
        opening_sound_enabled: true,
        opening_sound_preset: "cinematic_chime",
        opening_sound_custom_url: null,
        opening_sound_custom_name: null,
        opening_sound_volume: 0.8,
      },
    });

    render(
      <MemoryRouter>
        <AdminDashboardPage />
      </MemoryRouter>
    );

    const aiTab = await screen.findByRole("button", { name: /AI & System/i });
    fireEvent.click(aiTab);

    const presetSelect = await screen.findByLabelText("Opening Sound Preset");
    fireEvent.change(presetSelect, { target: { value: "theater_curtain" } });

    const volumeSlider = screen.getByLabelText("Opening Sound Volume");
    fireEvent.change(volumeSlider, { target: { value: "0.8" } });

    const previewBtn = screen.getByRole("button", { name: /Preview Sound/i });
    fireEvent.click(previewBtn);
    await waitFor(() => {
      expect(mockPlayOpeningSound).toHaveBeenCalledWith({
        preset: "theater_curtain",
        custom_audio_url: "https://res.cloudinary.com/demo/video/upload/v1/raid/opening-sounds/intro.wav",
        volume: 0.8,
      });
    });

    const saveBtn = screen.getByRole("button", { name: /Save Sound Settings/i });
    fireEvent.click(saveBtn);
    await waitFor(() => {
      expect(mockUpdateAdminSettings).toHaveBeenCalledWith({
        opening_sound_enabled: true,
        opening_sound_preset: "theater_curtain",
        opening_sound_volume: 0.8,
      });
    });

    const removeBtn = screen.getByRole("button", { name: /Remove Custom Audio/i });
    fireEvent.click(removeBtn);
    await waitFor(() => {
      expect(mockDeleteAdminOpeningSoundCustom).toHaveBeenCalledTimes(1);
    });
  });
});
