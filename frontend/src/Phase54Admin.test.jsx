import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import AdminLayout from "./components/AdminLayout";
import ProtectedRoute from "./components/ProtectedRoute";
import AdminDashboardPage from "./pages/AdminDashboardPage";
import AdminIntegrationsPage from "./pages/AdminIntegrationsPage";

const mocks = vi.hoisted(() => ({
  user: { id: "u-admin", username: "admin_user", role: "admin" },
  signOut: vi.fn(),
  fetchAdminOverview: vi.fn(),
  fetchAdminUsers: vi.fn(),
  fetchAdminUserDetail: vi.fn(),
  suspendAdminUser: vi.fn(),
  fetchModerationReports: vi.fn(),
  fetchPendingQuizQuestions: vi.fn(),
  fetchAdminAiStatus: vi.fn(),
  fetchAdminSettings: vi.fn(),
  fetchAdminAuditLogs: vi.fn(),
  fetchAdminIntegrations: vi.fn(),
  validateAndUpdateIntegrationKey: vi.fn(),
  testAdminIntegrationConnection: vi.fn(),
  rollbackAdminIntegrationKey: vi.fn(),
  inspectAdminCatalogItem: vi.fn(),
  fetchAdminFeaturedCatalog: vi.fn(),
}));

vi.mock("./context/AuthContext", () => ({
  useAuth: () => ({ isAuthenticated: true, user: mocks.user, signOut: mocks.signOut }),
}));

vi.mock("./api/adminApi", () => ({
  fetchAdminOverview: mocks.fetchAdminOverview,
  fetchAdminUsers: mocks.fetchAdminUsers,
  fetchAdminUserDetail: mocks.fetchAdminUserDetail,
  suspendAdminUser: mocks.suspendAdminUser,
  restoreAdminUser: vi.fn(),
  fetchModerationReports: mocks.fetchModerationReports,
  resolveModerationReport: vi.fn(),
  fetchPendingQuizQuestions: mocks.fetchPendingQuizQuestions,
  reviewQuizQuestion: vi.fn(),
  fetchAdminAiStatus: mocks.fetchAdminAiStatus,
  updateAdminAiConfig: vi.fn(),
  runAdminAiHealthCheck: vi.fn(),
  triggerAdminQuizBatch: vi.fn(),
  fetchAdminSettings: mocks.fetchAdminSettings,
  updateAdminSettings: vi.fn(),
  fetchAdminAuditLogs: mocks.fetchAdminAuditLogs,
  fetchAdminIntegrations: mocks.fetchAdminIntegrations,
  validateAndUpdateIntegrationKey: mocks.validateAndUpdateIntegrationKey,
  testAdminIntegrationConnection: mocks.testAdminIntegrationConnection,
  rollbackAdminIntegrationKey: mocks.rollbackAdminIntegrationKey,
  inspectAdminCatalogItem: mocks.inspectAdminCatalogItem,
  fetchAdminFeaturedCatalog: mocks.fetchAdminFeaturedCatalog,
}));

describe("Phase 5.4 AdminDashboardPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.user = { id: "u-admin", username: "admin_user", role: "admin" };
    mocks.fetchAdminOverview.mockResolvedValue({
      overview: {
        users: { total: 42, active_last_7_days: 15, active_window_days: 7, suspended: 1 },
        activity: { total_states: 120, reviews: 30, collections: 12 },
        gist: { total_stored: 20, ready_count: 18 },
        quizzes: { completed_matches: 9, pending_questions: 2 },
        moderation: { open_reports: 1 },
        ai: {
          primary_provider: "gemini",
          fallback_provider: "groq",
          providers: {
            gemini: { status: "healthy", requests: 10, successes: 10, failures: 0, avg_latency_ms: 210 },
            groq: { status: "healthy", requests: 1, successes: 1, failures: 0, avg_latency_ms: 140 },
          },
          tasks: { fallback_count: 1 },
        },
      },
    });
    mocks.fetchAdminUsers.mockResolvedValue({
      items: [{ id: "u-2", username: "rahul", display_name: "Rahul", email: "r@example.com", role: "user", account_status: "active" }],
    });
    mocks.suspendAdminUser.mockResolvedValue({ user: { id: "u-2", account_status: "suspended" } });
    mocks.fetchModerationReports.mockResolvedValue({ items: [] });
    mocks.fetchPendingQuizQuestions.mockResolvedValue({ items: [] });
    mocks.fetchAdminAiStatus.mockResolvedValue({
      ai: {
        primary_provider: "gemini",
        fallback_provider: "groq",
        providers: {
          gemini: { status: "healthy", requests: 10, successes: 10, failures: 0, avg_latency_ms: 210 },
          groq: { status: "healthy", requests: 1, successes: 1, failures: 0, avg_latency_ms: 140 },
        },
        tasks: { fallback_count: 1 },
      },
    });
    mocks.fetchAdminSettings.mockResolvedValue({ settings: { registration_enabled: true, maintenance_mode: false } });
    mocks.fetchAdminAuditLogs.mockResolvedValue({
      items: [{ id: "a1", action: "user_suspended", target_type: "user", target_id: "u-2", reason: "Spam", admin_username: "admin_user" }],
    });
  });

  afterEach(() => {
    cleanup();
  });

  it("blocks non-admin users from the admin dashboard", () => {
    mocks.user = { id: "u-normal", username: "normal", role: "user" };
    render(
      <MemoryRouter initialEntries={["/admin"]}>
        <Routes>
          <Route path="/admin" element={<AdminDashboardPage />} />
        </Routes>
      </MemoryRouter>
    );
    expect(screen.getByText("Access Restricted")).toBeTruthy();
  });

  it("renders admin overview, users suspension flow, AI status, and audit logs", async () => {
    render(
      <MemoryRouter initialEntries={["/admin"]}>
        <Routes>
          <Route path="/admin" element={<AdminDashboardPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText("42")).toBeTruthy();
    expect(screen.getByText(/Primary: gemini/i)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Users" }));
    expect(await screen.findByText(/Rahul/i)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Suspend" }));
    fireEvent.change(screen.getByLabelText("Suspension reason"), { target: { value: "Policy violation" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm Suspend" }));
    await waitFor(() => {
      expect(mocks.suspendAdminUser).toHaveBeenCalledWith("u-2", { reason: "Policy violation" });
    });

    fireEvent.click(screen.getByRole("button", { name: "Audit Logs" }));
    expect(await screen.findByText("user_suspended")).toBeTruthy();
  });

  it("renders CineMate-only ratings table accurately", async () => {
    mocks.fetchAdminOverview.mockResolvedValueOnce({
      overview: {
        users: { total: 10, active_accounts: 10, active_sessions: 3, active_last_7_days: 5, active_window_days: 7, suspended: 0 },
        ratings: {
          total: 4,
          movie_ratings: 4,
          tv_ratings: 0,
          average: 8.75,
          movie_average: 8.75,
          most_rated_movies: [{ tmdb_id: 299534, title: "Avengers: Endgame", rating_count: 4, average_rating: 8.75 }],
        },
        activity: { watched_titles: 12, watchlist_titles: 6, liked_titles: 5, activity_events: 20, recommendation_feedback: 2, reviews: 3, review_comments: 1 },
        ai: { primary_provider: "gemini", fallback_provider: "groq" },
      },
    });
    render(
      <MemoryRouter initialEntries={["/admin"]}>
        <Routes>
          <Route path="/admin" element={<AdminDashboardPage />} />
        </Routes>
      </MemoryRouter>
    );
    expect(await screen.findByText("Avengers: Endgame")).toBeTruthy();
    expect(screen.getAllByText("8.75 / 10").length).toBeGreaterThan(0);
  });

  it("renders dedicated admin header without user navigation links or alerts", async () => {
    render(
      <MemoryRouter initialEntries={["/admin"]}>
        <Routes>
          <Route element={<AdminLayout />}>
            <Route path="/admin" element={<AdminDashboardPage />} />
          </Route>
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByTestId("admin-header")).toBeTruthy();
    expect(screen.getByText("Admin")).toBeTruthy();
    expect(screen.getAllByText(/@admin_user/i).length).toBeGreaterThan(0);

    for (const forbidden of ["Discover", "Genres", "People", "Collections", "AI Assistant", "Find Friends", "Alerts", "Profile"]) {
      expect(screen.queryByRole("link", { name: forbidden })).toBeNull();
    }

    fireEvent.click(screen.getByRole("button", { name: "Logout" }));
    expect(mocks.signOut).toHaveBeenCalledTimes(1);
  });

  it("blocks normal users from /admin via ProtectedRoute role guard", async () => {
    mocks.user = { id: "u-regular", username: "regular_user", role: "user", onboarding_completed: true };
    render(
      <MemoryRouter initialEntries={["/admin"]}>
        <Routes>
          <Route path="/" element={<div>Normal Discover Home</div>} />
          <Route
            element={
              <ProtectedRoute
                requireOnboarded={false}
                allowedRoles={["admin"]}
                loginPath="/admin/login"
              />
            }
          >
            <Route path="/admin" element={<AdminDashboardPage />} />
          </Route>
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText("Normal Discover Home")).toBeTruthy();
    expect(screen.queryByText("CineMate Admin Dashboard")).toBeNull();
  });

  it("renders AdminIntegrationsPage with masked keys and validates replacement submission", async () => {
    mocks.fetchAdminIntegrations.mockResolvedValue({
      integrations: [
        {
          provider: "watchmode",
          label: "Watchmode",
          description: "Streaming availability",
          configured: true,
          source: "environment",
          masked_key: "••••1111",
          credential_version: 0,
          validation_status: "untested",
          can_rollback: false,
        },
      ],
    });
    mocks.validateAndUpdateIntegrationKey.mockResolvedValue({
      integration: {
        provider: "watchmode",
        label: "Watchmode",
        description: "Streaming availability",
        configured: true,
        source: "database_override",
        masked_key: "••••9999",
        credential_version: 1,
        validation_status: "valid",
        can_rollback: true,
        previous_masked_key: "••••1111",
      },
    });

    render(
      <MemoryRouter initialEntries={["/admin/integrations"]}>
        <Routes>
          <Route element={<AdminLayout />}>
            <Route path="/admin/integrations" element={<AdminIntegrationsPage />} />
          </Route>
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText("Watchmode")).toBeTruthy();
    expect(screen.getByText("••••1111")).toBeTruthy();

    const input = screen.getByPlaceholderText("Paste new Watchmode key");
    fireEvent.change(input, { target: { value: "wm_new_key_9999" } });
    fireEvent.click(screen.getByRole("button", { name: "Validate & Update" }));

    await waitFor(() => {
      expect(mocks.validateAndUpdateIntegrationKey).toHaveBeenCalledWith("watchmode", "wm_new_key_9999");
    });
    expect(await screen.findByText("••••9999")).toBeTruthy();
  });

  it("inspects a user in the Users tab with loading, details, activity summary, and empty moderation state", async () => {
    mocks.fetchAdminUsers.mockResolvedValue({
      items: [
        {
          id: "u-99",
          username: "inspect_me",
          display_name: "Inspect Me",
          email: "inspect@example.com",
          role: "user",
          account_status: "active",
        },
      ],
    });
    mocks.fetchAdminUserDetail.mockResolvedValue({
      user: {
        id: "u-99",
        username: "inspect_me",
        display_name: "Inspect Me",
        email: "inspect@example.com",
        role: "user",
        account_status: "active",
        profile_visibility: "public",
        created_at: "2026-12-01T10:00:00+00:00",
      },
      activity_summary: {
        watched_count: 14,
        watchlist_count: 5,
        ratings_count: 4,
        reviews_count: 2,
        collections_count: 1,
        active_sessions: 1,
      },
      moderation_history: [],
    });

    render(
      <MemoryRouter initialEntries={["/admin"]}>
        <Routes>
          <Route path="/admin" element={<AdminDashboardPage />} />
        </Routes>
      </MemoryRouter>
    );

    fireEvent.click(await screen.findByRole("button", { name: "Users" }));
    fireEvent.click(await screen.findByRole("button", { name: "Inspect" }));

    await waitFor(() => {
      expect(mocks.fetchAdminUserDetail).toHaveBeenCalledWith("u-99");
    });
    expect(await screen.findByTestId("admin-user-inspection")).toBeTruthy();
    expect(screen.getByText(/Account Inspection: @inspect_me/i)).toBeTruthy();
    expect(screen.getByText("01 December 2026")).toBeTruthy();
    expect(screen.getByText("14")).toBeTruthy();
    expect(screen.getByText("No moderation events recorded for this account.")).toBeTruthy();
  });

  it("inspects movie/TV metadata, clears stale results on error, and distinguishes TMDB timeout", async () => {
    mocks.fetchAdminFeaturedCatalog.mockResolvedValue({ editor_picks: [], talk_of_the_town: [] });
    mocks.inspectAdminCatalogItem
      .mockResolvedValueOnce({
        tmdb_id: 27205,
        media_type: "movie",
        title: "Inception",
        release_date: "2010-07-16",
        status: "Released",
        vote_average: 8.4,
        local_stats: { watched_count: 5, watchlist_count: 2, reviews_count: 1, approved_quiz_questions: 3 },
      })
      .mockRejectedValueOnce({ status: 504, code: "TMDB_TIMEOUT", message: "TMDB timed out" })
      .mockResolvedValueOnce({
        tmdb_id: 171802,
        media_type: "tv",
        title: "Blade Runner 2099",
        release_date: "2026-12-01",
        status: "In Production",
        vote_average: 0,
        local_stats: { watched_count: 0, watchlist_count: 1, reviews_count: 0, approved_quiz_questions: 0 },
      });

    render(
      <MemoryRouter initialEntries={["/admin"]}>
        <Routes>
          <Route path="/admin" element={<AdminDashboardPage />} />
        </Routes>
      </MemoryRouter>
    );

    fireEvent.click(await screen.findByRole("button", { name: "Movies & TV" }));
    expect(screen.getByText(/Enter a TMDB ID and click Inspect Metadata/i)).toBeTruthy();

    const input = screen.getByLabelText("Inspect TMDB ID");
    fireEvent.change(input, { target: { value: "27205" } });
    fireEvent.click(screen.getByRole("button", { name: "Inspect Metadata" }));

    expect(await screen.findByTestId("admin-catalog-inspection")).toBeTruthy();
    expect(screen.getByText("Inception")).toBeTruthy();
    // Does not auto-pin
    expect(screen.getByText("Editor's Picks (0)")).toBeTruthy();

    // Next search hits TMDB timeout -> clears Inception and shows timeout error
    fireEvent.change(input, { target: { value: "550" } });
    fireEvent.click(screen.getByRole("button", { name: "Inspect Metadata" }));

    expect(await screen.findByText(/TMDB request timed out/i)).toBeTruthy();
    expect(screen.queryByText("Inception")).toBeNull();

    // Repeated search for TV show succeeds without refresh
    fireEvent.change(screen.getByLabelText("Media type"), { target: { value: "tv" } });
    fireEvent.change(input, { target: { value: "171802" } });
    fireEvent.click(screen.getByRole("button", { name: "Inspect Metadata" }));

    expect(await screen.findByText("Blade Runner 2099")).toBeTruthy();
  });
});
