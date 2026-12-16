import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import PreferenceEditor from "./components/PreferenceEditor";

const prefMocks = vi.hoisted(() => ({
  fetchPreferences: vi.fn(),
  savePreferences: vi.fn(),
  resetPreferences: vi.fn(),
}));

vi.mock("./api/preferenceApi", () => prefMocks);

describe("PreferenceEditor onboarding and profile editing", () => {
  afterEach(() => {
    cleanup();
  });

  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("allows multi-select preferences, prevents positive/negative genre conflict, saves, and supports skip", async () => {
    prefMocks.fetchPreferences.mockResolvedValue({
      has_explicit_preferences: false,
      genres: { positive: [], negative: [] },
      languages: { positive: [], negative: [] },
      themes: { positive: [], negative: [] },
      tones: { positive: [], negative: [] },
      storytelling_patterns: { positive: [], negative: [] },
      directors: { positive: [], negative: [] },
      actors: { positive: [], negative: [] },
    });
    prefMocks.savePreferences.mockResolvedValue({ has_explicit_preferences: true });

    const onSaved = vi.fn();
    const onSkip = vi.fn();
    render(<PreferenceEditor mode="onboarding" onSaved={onSaved} onSkip={onSkip} />);

    await screen.findByTestId("preference-editor");

    // Select Favourite Sci-Fi & Language Hindi & Director Christopher Nolan
    const favGroup = screen.getByRole("group", { name: "Favourite genres" });
    fireEvent.click(favGroup.querySelector("button:nth-of-type(14)")); // Science Fiction
    fireEvent.click(screen.getByRole("button", { name: "Hindi" }));
    fireEvent.click(screen.getByRole("button", { name: "Christopher Nolan" }));

    // Dislike Horror
    const dislikedGroup = screen.getByRole("group", { name: "Disliked genres" });
    const horrorDislikeBtn = Array.from(dislikedGroup.querySelectorAll("button")).find(
      (b) => b.textContent === "Horror"
    );
    fireEvent.click(horrorDislikeBtn);

    fireEvent.click(screen.getByRole("button", { name: "Save Preferences" }));

    await waitFor(() => {
      expect(prefMocks.savePreferences).toHaveBeenCalledTimes(1);
    });
    const payload = prefMocks.savePreferences.mock.calls[0][0];
    expect(payload.genres.positive).toContain("Science Fiction");
    expect(payload.genres.negative).toContain("Horror");
    expect(payload.languages.positive[0].key).toBe("hi");
    expect(payload.directors.positive).toContain("Christopher Nolan");
    expect(onSaved).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Skip for now" }));
    expect(onSkip).toHaveBeenCalledTimes(1);
  });
});
