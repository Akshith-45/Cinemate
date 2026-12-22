import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import GoogleLoginButton from "./components/GoogleLoginButton";

const mocks = vi.hoisted(() => ({
  initGoogleOAuth: vi.fn(),
  loginWithGoogle: vi.fn(),
}));

vi.mock("./api/authApi", () => ({
  initGoogleOAuth: mocks.initGoogleOAuth,
  loginWithGoogle: mocks.loginWithGoogle,
}));

describe("GoogleLoginButton", () => {
  beforeEach(() => {
    mocks.initGoogleOAuth.mockReset();
    mocks.loginWithGoogle.mockReset();
  });

  afterEach(() => {
    cleanup();
    delete window.google;
  });

  it("initializes GIS with use_fedcm_for_button: true and preserves nonce/state callback flow", async () => {
    let capturedInitConfig = null;
    const renderButton = vi.fn();

    window.google = {
      accounts: {
        id: {
          initialize: vi.fn((cfg) => {
            capturedInitConfig = cfg;
          }),
          renderButton,
        },
      },
    };

    mocks.initGoogleOAuth.mockResolvedValueOnce({
      data: {
        state: "state-123",
        nonce: "nonce-456",
        google_client_id: "test-client-id.apps.googleusercontent.com",
        configured: true,
      },
    });
    mocks.loginWithGoogle.mockResolvedValueOnce({
      data: {
        user: { id: "u1", username: "cine_user" },
      },
    });

    const onSuccess = vi.fn();
    render(<GoogleLoginButton onSuccess={onSuccess} onError={vi.fn()} />);

    expect(await screen.findByTestId("google-signin-button")).toBeTruthy();

    await waitFor(() => {
      expect(window.google.accounts.id.initialize).toHaveBeenCalledTimes(1);
    });

    expect(capturedInitConfig).toMatchObject({
      client_id: "test-client-id.apps.googleusercontent.com",
      nonce: "nonce-456",
      use_fedcm_for_button: true,
    });
    expect(typeof capturedInitConfig.callback).toBe("function");
    expect(renderButton).toHaveBeenCalledTimes(1);

    await capturedInitConfig.callback({ credential: "mock-id-token" });

    expect(mocks.loginWithGoogle).toHaveBeenCalledWith({
      id_token: "mock-id-token",
      state: "state-123",
    });
    expect(onSuccess).toHaveBeenCalledWith({
      user: { id: "u1", username: "cine_user" },
    });
  });
});
