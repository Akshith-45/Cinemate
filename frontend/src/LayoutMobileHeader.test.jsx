import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import Layout from "./components/Layout";

vi.mock("./api/notificationApi", () => ({
  fetchUnreadNotificationCount: vi.fn().mockResolvedValue({ unread_count: 2 }),
}));

vi.mock("./components/OpeningSoundController", () => ({
  default: () => null,
}));

vi.mock("./context/AuthContext", () => ({
  useAuth: () => ({
    isAuthenticated: true,
    user: {
      id: "u1",
      username: "very_long_raid_username_12345",
      display_name: "Very Long RAID User",
      role: "user",
      onboarding_completed: true,
    },
    signOut: vi.fn(),
  }),
}));

describe("Layout responsive header username pill", () => {
  afterEach(() => {
    cleanup();
  });

  it("renders long usernames in .cm-user-link with full title while preserving Alerts, Logout, and Menu", async () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <Routes>
          <Route element={<Layout />}>
            <Route path="/" element={<div>Home</div>} />
          </Route>
        </Routes>
      </MemoryRouter>
    );

    const userPill = await screen.findByTitle("@very_long_raid_username_12345");
    expect(userPill.className).toContain("cm-user-link");
    expect(userPill.getAttribute("href")).toBe("/profile");
    expect(screen.getByRole("link", { name: /Notifications/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Logout" })).toBeTruthy();

    const menuBtn = screen.getByRole("button", { name: "Menu" });
    fireEvent.click(menuBtn);
    expect(screen.getByRole("button", { name: "Close" })).toBeTruthy();
  });
});
