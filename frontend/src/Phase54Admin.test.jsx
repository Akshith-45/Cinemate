import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import AdminDashboardPage from "./pages/AdminDashboardPage";

const mocks = vi.hoisted(() => ({
  user: { id: "u-admin", username: "admin_user", role: "admin" },
  fetchAdminOverview: vi.fn(),
  fetchAdminUsers: vi.fn(),
  suspendAdminUser: vi.fn(),
  fetchModerationReports: vi.fn(),
  fetchPendingQuizQuestions: vi.fn(),
  fetchAdminAiStatus: vi.fn(),
  fetchAdminSettings: vi.fn(),
  fetchAdminAuditLogs: vi.fn(),
}));

vi.mock("./context/AuthContext", () => ({
  useAuth: () => ({ isAuthenticated: true, user: mocks.user }),
}));

vi.mock("./api/adminApi", () => ({
  fetchAdminOverview: mocks.fetchAdminOverview,
  fetchAdminUsers: mocks.fetchAdminUsers,
  fetchAdminUserDetail: vi.fn(),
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
});
