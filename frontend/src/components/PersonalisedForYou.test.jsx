import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import PersonalisedForYou from "./PersonalisedForYou";

const mocks = vi.hoisted(() => ({
  fetchHomepageRecommendations: vi.fn(),
  fetchHiddenGems: vi.fn(),
  submitRecommendationFeedback: vi.fn(),
}));

vi.mock("../api/recommendationApi", () => ({
  fetchHomepageRecommendations: mocks.fetchHomepageRecommendations,
  fetchHiddenGems: mocks.fetchHiddenGems,
  submitRecommendationFeedback: mocks.submitRecommendationFeedback,
}));

function renderComponent() {
  return render(
    <MemoryRouter>
      <PersonalisedForYou />
    </MemoryRouter>
  );
}

describe("PersonalisedForYou", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("renders personalised sections, deduplicates across sections, and submits feedback", async () => {
    mocks.fetchHomepageRecommendations.mockResolvedValue({
      cold_start: false,
      sections: [
        {
          key: "your_next_obsession",
          title: "Your Next Obsession",
          subtitle: "Top hybrid picks",
          items: [
            {
              tmdb_id: 27205,
              media_type: "movie",
              title: "Inception",
              release_year: 2010,
              poster_path: "/inception.jpg",
              explanation: "Recommended because you enjoy Science Fiction.",
            },
          ],
        },
        {
          key: "hidden_gems",
          title: "Hidden Gems for Your Taste",
          subtitle: "Lesser-known picks",
          items: [
            // Duplicate Inception should be stripped across sections
            {
              tmdb_id: 27205,
              media_type: "movie",
              title: "Inception",
              release_year: 2010,
              explanation: "Duplicate",
            },
            {
              tmdb_id: 70523,
              media_type: "tv",
              title: "Dark",
              release_year: 2017,
              poster_path: "/dark.jpg",
              is_hidden_gem: true,
              explanation: "Hidden gem (8.4/10) matching Science Fiction.",
            },
          ],
        },
      ],
    });
    mocks.submitRecommendationFeedback.mockResolvedValue({ feedback_type: "not_interested" });

    renderComponent();

    expect(await screen.findAllByText("Inception")).toHaveLength(1);
    expect(screen.getByText("Your Next Obsession")).toBeTruthy();
    expect(screen.getByText("Hidden Gems for Your Taste")).toBeTruthy();
    expect(screen.getByText("Hidden gem (8.4/10) matching Science Fiction.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Like Inception" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Not interested in Inception" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Mark .* as watched/i })).toBeNull();

    const darkLink = screen.getByRole("link", { name: /Dark/i });
    expect(darkLink.getAttribute("href")).toBe("/tv/70523");

    fireEvent.click(screen.getByRole("button", { name: "Not interested in Inception" }));

    await waitFor(() => {
      expect(mocks.submitRecommendationFeedback).toHaveBeenCalledWith({
        tmdbId: 27205,
        mediaType: "movie",
        feedbackType: "not_interested",
      });
    });
    expect(screen.queryByText("Inception")).toBeNull();
  });

  it("renders empty state when no sections are available", async () => {
    mocks.fetchHomepageRecommendations.mockResolvedValue({ cold_start: true, sections: [] });
    mocks.fetchHiddenGems.mockResolvedValue({ items: [] });

    renderComponent();

    expect(await screen.findByText(/No personalised recommendations yet/i)).toBeTruthy();
  });

  it("keeps For You as a plain heading while subsections show independent loading skeletons", async () => {
    let resolveHomepage;
    let resolveGems;
    mocks.fetchHomepageRecommendations.mockReturnValue(
      new Promise((resolve) => {
        resolveHomepage = resolve;
      })
    );
    mocks.fetchHiddenGems.mockReturnValue(
      new Promise((resolve) => {
        resolveGems = resolve;
      })
    );

    renderComponent();

    const header = screen.getByTestId("for-you-header");
    expect(header.className).not.toContain("card");
    expect(screen.getByRole("heading", { name: "For You", level: 2 })).toBeTruthy();
    expect(
      screen.getByText(/Personalised recommendations, explanations, and Hidden Gems/i)
    ).toBeTruthy();

    // Both subsections show their own independent loading skeletons
    expect(screen.getByTestId("rec-subsection-loading-homepage")).toBeTruthy();
    const gemsSection = screen.getByTestId("rec-section-hidden_gems");
    expect(gemsSection.querySelector(".skeleton-card")).toBeTruthy();

    // Resolve Hidden Gems first — only Hidden Gems populates while homepage keeps loading
    resolveGems({
      items: [
        {
          tmdb_id: 70523,
          media_type: "tv",
          title: "Dark",
          release_year: 2017,
          poster_path: "/dark.jpg",
          explanation: "Hidden gem.",
        },
      ],
    });

    expect(await screen.findByText("Dark")).toBeTruthy();
    expect(screen.getByTestId("rec-subsection-loading-homepage")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "For You", level: 2 })).toBeTruthy();

    // Resolve homepage — primary subsection populates cleanly
    resolveHomepage({
      cold_start: false,
      sections: [
        {
          key: "your_next_obsession",
          title: "Your Next Obsession",
          subtitle: "Top hybrid picks",
          items: [
            {
              tmdb_id: 27205,
              media_type: "movie",
              title: "Inception",
              release_year: 2010,
              poster_path: "/inception.jpg",
              explanation: "Recommended because you enjoy Science Fiction.",
            },
          ],
        },
      ],
    });

    expect(await screen.findByText("Inception")).toBeTruthy();
    expect(screen.queryByTestId("rec-subsection-loading-homepage")).toBeNull();
    expect(screen.getByText("Dark")).toBeTruthy();
  });

  it("isolates subsection errors so one failing subsection does not hide For You or other sections", async () => {
    mocks.fetchHomepageRecommendations
      .mockRejectedValueOnce(new Error("Temporary network error"))
      .mockResolvedValueOnce({ cold_start: true, sections: [] });
    mocks.fetchHiddenGems.mockResolvedValue({
      items: [
        {
          tmdb_id: 70523,
          media_type: "tv",
          title: "Dark",
          release_year: 2017,
          poster_path: "/dark.jpg",
          explanation: "Hidden gem.",
        },
      ],
    });

    renderComponent();

    expect(await screen.findByText("Temporary network error")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "For You", level: 2 })).toBeTruthy();
    expect(screen.getByText("Dark")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    await waitFor(() => {
      expect(mocks.fetchHomepageRecommendations).toHaveBeenCalledTimes(2);
    });
  });
});
