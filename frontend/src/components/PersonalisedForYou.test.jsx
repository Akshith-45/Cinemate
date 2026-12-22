import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import PersonalisedForYou from "./PersonalisedForYou";

const mocks = vi.hoisted(() => ({
  fetchHomepageRecommendations: vi.fn(),
  fetchHiddenGems: vi.fn(),
}));

vi.mock("../api/recommendationApi", () => ({
  fetchHomepageRecommendations: mocks.fetchHomepageRecommendations,
  fetchHiddenGems: mocks.fetchHiddenGems,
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

  it("renders personalised sections consistently and never displays recommendation Like or Hide controls", async () => {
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
    renderComponent();

    expect(await screen.findAllByText("Inception")).toHaveLength(1);
    expect(screen.getByText("Your Next Obsession")).toBeTruthy();
    expect(screen.getByText("Hidden Gems for Your Taste")).toBeTruthy();
    expect(screen.getByText("Hidden gem (8.4/10) matching Science Fiction.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Like Inception" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Not interested in Inception" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Like Dark" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Not interested in Dark" })).toBeNull();
    expect(screen.queryByText("Like")).toBeNull();
    expect(screen.queryByText("Hide")).toBeNull();
    expect(screen.queryByRole("button", { name: /Mark .* as watched/i })).toBeNull();

    const darkLink = screen.getByRole("link", { name: /Dark/i });
    expect(darkLink.getAttribute("href")).toBe("/tv/70523");

    expect(screen.queryByText("rec-feedback-row")).toBeNull();
  });

  it("removes recommendation feedback controls across every personalised section", async () => {
    const sections = [
      ["your_next_obsession", "Your Next Obsession"],
      ["because_you_love_genres", "Because You Love These Genres"],
      ["people_with_your_taste", "People With Your Taste Also Enjoyed"],
      ["hidden_gems", "Hidden Gems for Your Taste"],
      ["more_like_favourites", "More Like Your Favourite Movies"],
      ["beyond_your_usual_genres", "Beyond Your Usual Genres"],
      ["directors_to_explore", "Directors You Should Explore"],
      ["your_kind_of_cinema", "Your Kind of Cinema"],
    ];

    mocks.fetchHomepageRecommendations.mockResolvedValue({
      cold_start: false,
      sections: sections.map(([key, title], index) => ({
        key,
        title,
        subtitle: "Personalised recommendation section",
        items: [
          {
            tmdb_id: 100 + index,
            media_type: "movie",
            title: `Recommendation ${index + 1}`,
            release_year: 2020 + index,
            poster_path: `/poster-${index + 1}.jpg`,
            explanation: `Why recommendation ${index + 1} matches this taste.`,
          },
        ],
      })),
    });
    mocks.fetchHiddenGems.mockResolvedValue({ items: [] });

    renderComponent();

    for (const [, title] of sections) {
      expect(await screen.findByText(title)).toBeTruthy();
    }

    expect(document.querySelectorAll(".rec-feedback-row")).toHaveLength(0);
    expect(document.querySelectorAll(".rec-fb-btn")).toHaveLength(0);
    expect(screen.queryByRole("button", { name: /^Like / })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Hide$|^Not interested in / })).toBeNull();

    const firstLink = screen.getByRole("link", { name: /Recommendation 1/i });
    expect(firstLink.getAttribute("href")).toBe("/movies/100");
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
