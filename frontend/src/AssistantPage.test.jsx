import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import AssistantPage from "./pages/AssistantPage";

const mocks = vi.hoisted(() => ({
  sendAssistantMessage: vi.fn(),
}));

vi.mock("./api/assistantApi", () => ({
  sendAssistantMessage: mocks.sendAssistantMessage,
}));

vi.mock("./context/AuthContext", () => ({
  useOptionalAuth: () => ({ isAuthenticated: false }),
}));

describe("AssistantPage optimization and UX", () => {
  beforeEach(() => {
    mocks.sendAssistantMessage.mockReset();
    window.sessionStorage.clear();
  });

  afterEach(() => {
    cleanup();
    window.sessionStorage.clear();
  });

  it("supports retry on failure, persists chat history in sessionStorage, and clears chat", async () => {
    mocks.sendAssistantMessage
      .mockRejectedValueOnce(new Error("AI provider busy"))
      .mockResolvedValueOnce({
        reply: "Try Arrival for thoughtful sci-fi.",
        provider_used: "groq",
        provider_status: "fallback",
        personalized: false,
        recommendations: [
          {
            tmdb_id: 329865,
            media_type: "movie",
            title: "Arrival",
            poster_path: "/arrival.jpg",
            release_date: "2016-11-11",
            vote_average: 7.9,
            reason: "Linguistic sci-fi.",
          },
        ],
      });

    render(
      <MemoryRouter>
        <AssistantPage />
      </MemoryRouter>
    );

    const input = screen.getByLabelText(/Message RAID AI Assistant/i);
    expect(screen.getByText("What should I watch next based on my RAID history?")).toBeTruthy();
    expect(screen.queryByText(/CineMate/i)).toBeNull();
    fireEvent.change(input, { target: { value: "First contact sci-fi" } });
    fireEvent.click(screen.getByRole("button", { name: /Ask AI/i }));

    expect(await screen.findByText(/AI provider busy/i)).toBeTruthy();
    const retryBtn = screen.getByRole("button", { name: /Retry/i });
    fireEvent.click(retryBtn);

    expect(await screen.findByText("Arrival")).toBeTruthy();
    expect(screen.getByText(/Try Arrival for thoughtful sci-fi/i)).toBeTruthy();
    expect(screen.getByText(/Catalog fallback/i)).toBeTruthy();

    // Persisted in sessionStorage
    await waitFor(() => {
      const saved = JSON.parse(window.sessionStorage.getItem("cinemate:assistant:history") || "[]");
      expect(saved.length).toBeGreaterThanOrEqual(3);
    });

    // Clear Chat resets back to welcome message
    fireEvent.click(screen.getByRole("button", { name: /Clear Chat/i }));
    await waitFor(() => {
      expect(screen.queryByText("Arrival")).toBeNull();
    });
  });
});
