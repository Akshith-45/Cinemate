import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

import { normalizeLoginIdentifier } from "./utils/loginIdentifier";
import { AuthProvider } from "./context/AuthContext";
import LoginPage from "./pages/LoginPage";

function jsonResponse(data, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => null },
    text: async () => JSON.stringify(data),
  };
}

describe("Login identifier @ normalization", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("strips only a single leading @ for username handles and preserves emails", () => {
    expect(normalizeLoginIdentifier("cine_fan")).toBe("cine_fan");
    expect(normalizeLoginIdentifier("@cine_fan")).toBe("cine_fan");
    expect(normalizeLoginIdentifier("  @Cine_Fan  ")).toBe("Cine_Fan");
    expect(normalizeLoginIdentifier("cine_fan@example.com")).toBe("cine_fan@example.com");
    expect(normalizeLoginIdentifier("@@cine_fan")).toBe("@@cine_fan");
    expect(normalizeLoginIdentifier("@")).toBe("@");
    expect(normalizeLoginIdentifier("@cine_fan@example.com")).toBe("@cine_fan@example.com");
  });

  async function renderLoginAndSubmit(identifierValue) {
    const loginBodies = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (url, init) => {
      const path = String(url).replace(/^https?:\/\/[^/]+\/api/, "");
      if (path === "/auth/me") {
        return jsonResponse({ success: false, error: { code: "UNAUTHORIZED" } }, 401);
      }
      if (path === "/auth/login") {
        loginBodies.push(JSON.parse(init.body));
        return jsonResponse({
          success: true,
          data: {
            user: {
              id: "u1",
              username: "cine_fan",
              email: "cine_fan@example.com",
              role: "user",
              onboarding_completed: true,
            },
            csrf_token: "csrf-1",
          },
        });
      }
      return jsonResponse({ success: true, data: {} });
    });

    render(
      <MemoryRouter initialEntries={["/login"]}>
        <AuthProvider>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/profile" element={<div>Profile Page</div>} />
            <Route path="/" element={<div>Discover Home</div>} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>
    );

    const identifierInput = await screen.findByPlaceholderText("e.g. cinephile or you@example.com");
    const passwordInput = screen.getByPlaceholderText("Enter your password");
    const submitBtn = screen.getByRole("button", { name: "Sign In" });

    fireEvent.change(identifierInput, { target: { value: identifierValue } });
    fireEvent.change(passwordInput, { target: { value: "StrongPass123!" } });
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(loginBodies.length).toBe(1);
    });
    return loginBodies[0];
  }

  it("submits normalized username without leading @ on LoginPage", async () => {
    const body = await renderLoginAndSubmit("  @cine_fan  ");
    expect(body).toEqual({
      identifier: "cine_fan",
      password: "StrongPass123!",
    });
  });

  it("preserves email address on LoginPage", async () => {
    const body = await renderLoginAndSubmit("cine_fan@example.com");
    expect(body).toEqual({
      identifier: "cine_fan@example.com",
      password: "StrongPass123!",
    });
  });
});
