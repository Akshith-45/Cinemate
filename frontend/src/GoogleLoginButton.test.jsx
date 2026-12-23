import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import GoogleLoginButton from "./components/GoogleLoginButton";

const mocks = vi.hoisted(() => ({
  initGoogleOAuth: vi.fn(),
  loginWithGoogle: vi.fn(),
}));

vi.mock("./api/authApi", () => ({
  initGoogleOAuth: mocks.initGoogleOAuth,
  loginWithGoogle: mocks.loginWithGoogle,
}));

function setupMockGis() {
  let capturedInitConfig = null;
  const prompt = vi.fn();
  const renderButton = vi.fn((container) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = "Continue with Google";
    btn.addEventListener("click", () => {
      capturedInitConfig?.callback?.({ credential: "mock-id-token" });
    });
    btn.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        capturedInitConfig?.callback?.({ credential: "mock-id-token" });
      }
    });
    container.appendChild(btn);
  });

  window.google = {
    accounts: {
      id: {
        initialize: vi.fn((cfg) => {
          capturedInitConfig = cfg;
        }),
        renderButton,
        prompt,
      },
    },
  };

  return {
    getInitConfig: () => capturedInitConfig,
    renderButton,
    prompt,
  };
}

describe("GoogleLoginButton", () => {
  beforeEach(() => {
    mocks.initGoogleOAuth.mockReset();
    mocks.loginWithGoogle.mockReset();
  });

  afterEach(() => {
    cleanup();
    delete window.google;
  });

  it("initializes GIS with use_fedcm_for_button: true, preserves nonce/state callback, and never uses One Tap prompt", async () => {
    const { getInitConfig, renderButton, prompt } = setupMockGis();

    mocks.initGoogleOAuth.mockResolvedValueOnce({
      data: {
        state: "state-123",
        nonce: "nonce-456",
        google_client_id: "test-client-id.apps.googleusercontent.com",
        configured: true,
      },
    });
    mocks.loginWithGoogle.mockResolvedValueOnce({
      data: { user: { id: "u1", username: "cine_user" } },
    });

    const onSuccess = vi.fn();
    render(<GoogleLoginButton onSuccess={onSuccess} onError={vi.fn()} />);

    const slot = await screen.findByTestId("google-signin-button");
    expect(slot.getAttribute("aria-label")).toBe("Continue with Google");
    expect(slot.className).toContain("cm-google-btn-slot");

    await waitFor(() => {
      expect(window.google.accounts.id.initialize).toHaveBeenCalledTimes(1);
    });

    expect(getInitConfig()).toMatchObject({
      client_id: "test-client-id.apps.googleusercontent.com",
      nonce: "nonce-456",
      use_fedcm_for_button: true,
    });
    expect(renderButton).toHaveBeenCalledWith(
      expect.any(HTMLElement),
      expect.objectContaining({
        theme: "filled_black",
        size: "large",
        text: "continue_with",
        shape: "rectangular",
      })
    );

    const gisBtn = screen.getByRole("button", { name: "Continue with Google" });
    gisBtn.focus();
    expect(document.activeElement).toBe(gisBtn);

    fireEvent.click(gisBtn);
    await waitFor(() => {
      expect(mocks.loginWithGoogle).toHaveBeenCalledWith({
        id_token: "mock-id-token",
        state: "state-123",
      });
    });
    expect(onSuccess).toHaveBeenCalledWith({ user: { id: "u1", username: "cine_user" } });
    expect(prompt).not.toHaveBeenCalled();
  });

  it("supports Enter and Space key activation without One Tap prompt fallback", async () => {
    const { prompt } = setupMockGis();

    mocks.initGoogleOAuth.mockResolvedValue({
      data: {
        state: "state-kbd",
        nonce: "nonce-kbd",
        google_client_id: "test-client-id.apps.googleusercontent.com",
        configured: true,
      },
    });
    mocks.loginWithGoogle.mockResolvedValue({
      data: { user: { id: "u2", username: "kbd_user" } },
    });

    const onSuccess = vi.fn();
    render(<GoogleLoginButton onSuccess={onSuccess} onError={vi.fn()} />);

    const gisBtn = await screen.findByRole("button", { name: "Continue with Google" });
    gisBtn.focus();
    fireEvent.keyDown(gisBtn, { key: "Enter" });
    await waitFor(() => {
      expect(mocks.loginWithGoogle).toHaveBeenCalledTimes(1);
    });

    fireEvent.keyDown(gisBtn, { key: " " });
    await waitFor(() => {
      expect(mocks.loginWithGoogle).toHaveBeenCalledTimes(2);
    });
    expect(prompt).not.toHaveBeenCalled();
  });

  it("prevents duplicate authentication attempts while a login request is in flight", async () => {
    const { getInitConfig } = setupMockGis();
    let resolveLogin;
    mocks.initGoogleOAuth.mockResolvedValueOnce({
      data: {
        state: "state-dup",
        nonce: "nonce-dup",
        google_client_id: "test-client-id.apps.googleusercontent.com",
        configured: true,
      },
    });
    mocks.loginWithGoogle.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveLogin = resolve;
        })
    );

    render(<GoogleLoginButton onSuccess={vi.fn()} onError={vi.fn()} />);
    await screen.findByRole("button", { name: "Continue with Google" });

    // Rapid duplicate callback invocations while first login is pending
    getInitConfig().callback({ credential: "mock-id-token" });
    getInitConfig().callback({ credential: "mock-id-token" });

    expect(mocks.loginWithGoogle).toHaveBeenCalledTimes(1);
    await waitFor(() => {
      expect(screen.getByTestId("google-signin-button").getAttribute("aria-busy")).toBe("true");
    });

    resolveLogin({ data: { user: { id: "u1" } } });
    await waitFor(() => {
      expect(screen.getByTestId("google-signin-button").getAttribute("aria-busy")).toBe("false");
    });
  });

  it("renders error alert when GIS initialization fails and warning when unconfigured", async () => {
    mocks.initGoogleOAuth.mockRejectedValueOnce(new Error("OAuth init unavailable"));
    const { rerender } = render(<GoogleLoginButton onSuccess={vi.fn()} onError={vi.fn()} />);
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByText("OAuth init unavailable")).toBeTruthy();

    mocks.initGoogleOAuth.mockResolvedValueOnce({ data: { configured: false } });
    rerender(<GoogleLoginButton key="unconfigured" onSuccess={vi.fn()} onError={vi.fn()} />);
    expect(await screen.findByText(/Google OAuth is not configured yet/i)).toBeTruthy();
  });
});
