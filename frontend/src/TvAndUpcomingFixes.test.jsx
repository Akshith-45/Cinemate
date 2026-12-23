import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import DiscoverPage from "./pages/DiscoverPage";

const mocks = vi.hoisted(() => ({
  searchIntelligentMovies: vi.fn(),
  discoverMovies: vi.fn(),
  discoverTv: vi.fn(),
  fetchMovieGenres: vi.fn(),
  fetchTvGenres: vi.fn(),
  fetchTrending: vi.fn(),
  fetchPopularMovies: vi.fn(),
  fetchNowPlayingMovies: vi.fn(),
  fetchUpcomingMovies: vi.fn(),
  fetchCuratedCatalog: vi.fn(),
  fetchTheatricalSpotlight: vi.fn(),
}));

vi.mock("./context/AuthContext", () => ({
  useOptionalAuth: () => ({ isAuthenticated: false, user: null }),
}));

vi.mock("./components/PersonalisedForYou", () => ({
  default: () => null,
}));

vi.mock("./api/movieApi", async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    searchIntelligentMovies: mocks.searchIntelligentMovies,
    discoverMovies: mocks.discoverMovies,
    discoverTv: mocks.discoverTv,
    fetchMovieGenres: mocks.fetchMovieGenres,
    fetchTvGenres: mocks.fetchTvGenres,
    fetchTrending: mocks.fetchTrending,
    fetchPopularMovies: mocks.fetchPopularMovies,
    fetchNowPlayingMovies: mocks.fetchNowPlayingMovies,
    fetchUpcomingMovies: mocks.fetchUpcomingMovies,
    fetchCuratedCatalog: mocks.fetchCuratedCatalog,
    fetchTheatricalSpotlight: mocks.fetchTheatricalSpotlight,
  };
});

describe("TV Series Support & Upcoming Movies Accuracy", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((fn) => fn.mockReset());
    mocks.fetchMovieGenres.mockResolvedValue({ data: { genres: [{ id: 28, name: "Action" }] } });
    mocks.fetchTvGenres.mockResolvedValue({ data: { genres: [{ id: 10765, name: "Sci-Fi & Fantasy" }] } });
    mocks.fetchTrending.mockResolvedValue({ data: { results: [] } });
    mocks.fetchPopularMovies.mockResolvedValue({ data: { results: [] } });
    mocks.fetchNowPlayingMovies.mockResolvedValue({ data: { results: [] } });
    mocks.fetchCuratedCatalog.mockResolvedValue({ data: { editor_picks: [], talk_of_the_town: [] } });
    mocks.fetchTheatricalSpotlight.mockResolvedValue({ data: { candidates: [], spotlight: null } });

    const futureDate = new Date(Date.now() + 30 * 24 * 60 * 60 * 1000).toISOString().slice(0, 10);
    mocks.fetchUpcomingMovies.mockResolvedValue({
      data: {
        results: [
          {
            id: 1062722,
            title: "Frankenstein",
            release_date: "2025-10-17",
            media_type: "movie",
          },
          {
            id: 999002,
            title: "Future Odyssey",
            release_date: futureDate,
            media_type: "movie",
          },
        ],
      },
    });
  });

  afterEach(() => {
    cleanup();
  });

  it("filters out already-released Frankenstein from Upcoming Movies while preserving genuinely upcoming titles", async () => {
    render(
      <MemoryRouter>
        <DiscoverPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("Future Odyssey")).toBeTruthy();
    expect(screen.queryByText("Frankenstein")).toBeNull();
  });

  it("supports All, Movies, and TV Shows modes in Discover search and links TV results to /tv/:id", async () => {
    mocks.searchIntelligentMovies.mockImplementation(async ({ media_type }) => {
      if (media_type === "tv") {
        return {
          data: {
            results: [
              { id: 1399, media_type: "tv", name: "Game of Thrones", first_air_date: "2011-04-17" },
            ],
            page: 1,
            total_pages: 1,
          },
        };
      }
      return {
        data: {
          results: [
            { id: 124364, media_type: "tv", name: "FROM", first_air_date: "2022-02-20" },
            { id: 27205, media_type: "movie", title: "Inception", release_date: "2010-07-16" },
          ],
          page: 1,
          total_pages: 1,
        },
      };
    });

    render(
      <MemoryRouter>
        <DiscoverPage />
      </MemoryRouter>
    );

    // Default All mode returns mixed TV + Movie results and neutral/mixed labels
    expect(screen.getByText("Trending Now")).toBeTruthy();
    const searchInput = screen.getByRole("searchbox");
    expect(searchInput.getAttribute("placeholder")).toBe("Search movies and TV shows...");
    fireEvent.change(searchInput, { target: { value: "From" } });

    const fromTitle = await screen.findByText("FROM");
    expect(fromTitle.closest("a")?.getAttribute("href")).toBe("/tv/124364");
    const inceptionTitle = await screen.findByText("Inception");
    expect(inceptionTitle.closest("a")?.getAttribute("href")).toBe("/movies/27205");

    // Switch to TV Shows mode and verify TV-specific headings & placeholder
    fireEvent.click(screen.getByRole("button", { name: "TV Shows" }));
    expect(searchInput.getAttribute("placeholder")).toBe("Search TV shows by title...");
    fireEvent.change(searchInput, { target: { value: "" } });
    expect(await screen.findByText("Trending TV Shows")).toBeTruthy();
    expect(screen.queryByText("Popular Movies")).toBeNull();
    expect(screen.queryByText("Now Playing")).toBeNull();
    expect(screen.queryByText("Upcoming Movies")).toBeNull();
    fireEvent.change(searchInput, { target: { value: "Game of Thrones" } });

    const gotTitle = await screen.findByText("Game of Thrones");
    expect(gotTitle.closest("a")?.getAttribute("href")).toBe("/tv/1399");
    await waitFor(() => {
      expect(mocks.searchIntelligentMovies).toHaveBeenCalledWith(
        expect.objectContaining({ query: "Game of Thrones", media_type: "tv" }),
        expect.any(Object)
      );
    });
  });
});
