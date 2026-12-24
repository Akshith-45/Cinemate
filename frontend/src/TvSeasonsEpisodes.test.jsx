import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import MovieDetailsPage from "./pages/MovieDetailsPage";

const mocks = vi.hoisted(() => ({
  useAuth: vi.fn(() => ({ isAuthenticated: false, user: null })),
  fetchMovieDetails: vi.fn(),
  fetchTvDetails: vi.fn(),
  fetchTvSeasonDetails: vi.fn(),
  fetchMovieWatchProviders: vi.fn(),
  fetchTvWatchProviders: vi.fn(),
  fetchIntelligentSimilar: vi.fn(),
  peekIntelligentSimilar: vi.fn(),
}));

vi.mock("./context/AuthContext", () => ({
  useAuth: () => mocks.useAuth(),
}));

vi.mock("./components/MovieActivityControls", () => ({
  default: () => <div data-testid="activity-controls" />,
}));

vi.mock("./components/MovieReviewsSection", () => ({
  default: () => <div data-testid="reviews-section" />,
}));

vi.mock("./components/AddToCollectionModal", () => ({
  default: () => null,
}));

vi.mock("./components/ShareMediaModal", () => ({
  default: () => null,
}));

vi.mock("./api/movieApi", async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    fetchMovieDetails: mocks.fetchMovieDetails,
    fetchTvDetails: mocks.fetchTvDetails,
    fetchTvSeasonDetails: mocks.fetchTvSeasonDetails,
    fetchMovieWatchProviders: mocks.fetchMovieWatchProviders,
    fetchTvWatchProviders: mocks.fetchTvWatchProviders,
    fetchIntelligentSimilar: mocks.fetchIntelligentSimilar,
    peekIntelligentSimilar: mocks.peekIntelligentSimilar,
  };
});

describe("TV Seasons & Episodes UI on MovieDetailsPage", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((fn) => fn.mockReset());
    mocks.useAuth.mockReturnValue({ isAuthenticated: false, user: null });
    mocks.peekIntelligentSimilar.mockReturnValue(null);
    mocks.fetchIntelligentSimilar.mockResolvedValue({ data: { items: [], related_content: [] } });
    mocks.fetchMovieWatchProviders.mockResolvedValue({ data: { country: "IN", providers: {} } });
    mocks.fetchTvWatchProviders.mockResolvedValue({ data: { country: "IN", providers: {} } });
  });

  afterEach(() => {
    cleanup();
  });

  it("renders Game of Thrones seasons, handles Season 0 Specials, switches seasons, and retries failed episodes", async () => {
    mocks.fetchTvDetails.mockResolvedValue({
      data: {
        id: 1399,
        name: "Game of Thrones",
        first_air_date: "2011-04-17",
        number_of_seasons: 8,
        number_of_episodes: 73,
        seasons: [
          { id: 3627, season_number: 0, name: "Specials", episode_count: 10, poster_path: "/sp.jpg", overview: "Behind the scenes." },
          { id: 3624, season_number: 1, name: "Season 1", episode_count: 10, air_date: "2011-04-17", poster_path: "/s1.jpg", overview: "Winter is coming." },
          { id: 3625, season_number: 2, name: "Season 2", episode_count: 10, air_date: "2012-04-01", poster_path: "/s2.jpg", overview: "The cold winds are rising." },
        ],
        credits: { cast: [], crew: [] },
        videos: { results: [] },
      },
    });

    mocks.fetchTvSeasonDetails.mockImplementation(async (_id, seasonNum) => {
      if (Number(seasonNum) === 1) {
        return {
          data: {
            season_number: 1,
            episodes: [
              {
                id: 63056,
                episode_number: 1,
                name: "Winter Is Coming",
                air_date: "2011-04-17",
                runtime: 62,
                still_path: "/ep1.jpg",
                overview: "Jon Arryn dies.",
              },
            ],
          },
        };
      }
      if (Number(seasonNum) === 2) {
        throw new Error("Temporary season fetch failure");
      }
      return {
        data: {
          season_number: 0,
          episodes: [
            {
              id: 99001,
              episode_number: 1,
              name: "Inside Game of Thrones",
              air_date: "2011-04-03",
              overview: "Special documentary.",
            },
          ],
        },
      };
    });

    render(
      <MemoryRouter initialEntries={["/tv/1399"]}>
        <Routes>
          <Route path="/tv/:tmdbId" element={<MovieDetailsPage mediaType="tv" />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByRole("heading", { name: "Game of Thrones" })).toBeTruthy();
    expect(screen.getByTestId("tv-seasons-summary-pill").textContent).toContain("8 Seasons · 73 Episodes");
    expect(screen.getByTestId("tv-seasons-section")).toBeTruthy();

    // Season 1 is selected by default and Specials (Season 0) is ordered after regular seasons
    const tabs = screen.getAllByRole("tab");
    expect(tabs[0].textContent).toContain("Season 1");
    expect(tabs[tabs.length - 1].textContent).toContain("Specials");
    expect(await screen.findByText("Winter Is Coming")).toBeTruthy();

    // Switching to Season 2 shows error + Retry button, then succeeds on retry
    fireEvent.click(tabs[1]);
    expect(await screen.findByText("Temporary season fetch failure")).toBeTruthy();

    mocks.fetchTvSeasonDetails.mockResolvedValueOnce({
      data: {
        season_number: 2,
        episodes: [
          {
            id: 63066,
            episode_number: 1,
            name: "The North Remembers",
            air_date: "2012-04-01",
            runtime: 53,
            overview: "Tyrion arrives in King's Landing.",
          },
        ],
      },
    });
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("The North Remembers")).toBeTruthy();

    // Switching to Specials (Season 0) loads specials episodes
    fireEvent.click(tabs[2]);
    expect(await screen.findByText("Inside Game of Thrones")).toBeTruthy();
  });

  it("renders a second TV series (Stranger Things 66732) and excludes Seasons section on movie pages", async () => {
    mocks.fetchTvDetails.mockResolvedValue({
      data: {
        id: 66732,
        name: "Stranger Things",
        first_air_date: "2016-07-15",
        number_of_seasons: 4,
        number_of_episodes: 34,
        seasons: [
          { id: 77680, season_number: 1, name: "Season 1", episode_count: 8, air_date: "2016-07-15", overview: "Hawkins, 1983." },
        ],
        credits: { cast: [], crew: [] },
        videos: { results: [] },
      },
    });
    mocks.fetchTvSeasonDetails.mockResolvedValue({
      data: {
        season_number: 1,
        episodes: [
          {
            id: 1198665,
            episode_number: 1,
            name: "Chapter One: The Vanishing of Will Byers",
            air_date: "2016-07-15",
            runtime: 47,
            overview: "Will disappears.",
          },
        ],
      },
    });

    const { unmount } = render(
      <MemoryRouter initialEntries={["/tv/66732"]}>
        <Routes>
          <Route path="/tv/:tmdbId" element={<MovieDetailsPage mediaType="tv" />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText("Chapter One: The Vanishing of Will Byers")).toBeTruthy();
    expect(screen.getByTestId("tv-seasons-summary-pill").textContent).toContain("4 Seasons · 34 Episodes");
    unmount();

    mocks.fetchMovieDetails.mockResolvedValue({
      data: {
        id: 299534,
        title: "Avengers: Endgame",
        release_date: "2019-04-24",
        runtime: 181,
        credits: { cast: [], crew: [] },
        videos: { results: [] },
      },
    });

    render(
      <MemoryRouter initialEntries={["/movies/299534"]}>
        <Routes>
          <Route path="/movies/:tmdbId" element={<MovieDetailsPage mediaType="movie" />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByRole("heading", { name: "Avengers: Endgame" })).toBeTruthy();
    await waitFor(() => {
      expect(screen.queryByTestId("tv-seasons-section")).toBeNull();
      expect(screen.queryByTestId("tv-seasons-summary-pill")).toBeNull();
    });
  });

  it("handles empty episode lists, rapid season switching AbortController cancellation, and 50+ episode pagination", async () => {
    const signalsBySeason = {};
    let resolveSeason1;
    const season1Promise = new Promise((resolve) => {
      resolveSeason1 = resolve;
    });

    mocks.fetchTvDetails.mockResolvedValue({
      data: {
        id: 1399,
        name: "Game of Thrones",
        first_air_date: "2011-04-17",
        number_of_seasons: 2,
        number_of_episodes: 55,
        seasons: [
          { id: 3624, season_number: 1, name: "Season 1", episode_count: 10 },
          { id: 3625, season_number: 2, name: "Season 2", episode_count: 0 },
          { id: 3627, season_number: 0, name: "Specials", episode_count: 55 },
        ],
        credits: { cast: [], crew: [] },
        videos: { results: [] },
      },
    });

    mocks.fetchTvSeasonDetails.mockImplementation((_id, seasonNum, _params, options) => {
      const sNum = Number(seasonNum);
      signalsBySeason[sNum] = options?.signal;
      if (sNum === 1) {
        return season1Promise;
      }
      if (sNum === 2) {
        return Promise.resolve({ data: { season_number: 2, episodes: [] } });
      }
      return Promise.resolve({
        data: {
          season_number: 0,
          episodes: Array.from({ length: 55 }, (_, i) => ({
            id: 9000 + i,
            episode_number: i + 1,
            name: `Special Episode ${i + 1}`,
            overview: `Overview ${i + 1}`,
          })),
        },
      });
    });

    render(
      <MemoryRouter initialEntries={["/tv/1399"]}>
        <Routes>
          <Route path="/tv/:tmdbId" element={<MovieDetailsPage mediaType="tv" />} />
        </Routes>
      </MemoryRouter>
    );

    const tabs = await screen.findAllByRole("tab");
    await waitFor(() => {
      expect(signalsBySeason[1]).toBeTruthy();
    });

    // Rapidly switch to Season 2 before Season 1 resolves -> Season 1 signal must be aborted
    fireEvent.click(tabs[1]);
    expect(signalsBySeason[1].aborted).toBe(true);
    expect(await screen.findByText("No episodes listed for this season yet.")).toBeTruthy();

    // Even if Season 1 resolves late, stale result is ignored
    resolveSeason1({
      data: {
        season_number: 1,
        episodes: [{ id: 1, episode_number: 1, name: "Stale Season 1 Episode" }],
      },
    });
    await waitFor(() => {
      expect(screen.queryByText("Stale Season 1 Episode")).toBeNull();
    });

    // Switch to Specials (55 episodes) -> renders 50 initially + Show More button
    fireEvent.click(tabs[2]);
    expect(await screen.findByText("Special Episode 50")).toBeTruthy();
    expect(screen.queryByText("Special Episode 51")).toBeNull();

    const showMoreBtn = screen.getByRole("button", { name: "Show More Episodes (5 remaining)" });
    fireEvent.click(showMoreBtn);
    expect(await screen.findByText("Special Episode 55")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Show More Episodes/i })).toBeNull();
  });

  it("renders authenticated /tv/66732 episodes without isDateReleased crash and blocks unreleased/invalid episodes", async () => {
    mocks.useAuth.mockReturnValue({
      isAuthenticated: true,
      user: { id: "user-1", username: "alex_v", preferred_country: "IN" },
    });

    mocks.fetchTvDetails.mockResolvedValue({
      data: {
        id: 66732,
        name: "Stranger Things",
        first_air_date: "2016-07-15",
        number_of_seasons: 5,
        number_of_episodes: 42,
        seasons: [
          { id: 77680, season_number: 5, name: "Season 5", episode_count: 3, air_date: "2025-11-26" },
        ],
        credits: { cast: [], crew: [] },
        videos: { results: [] },
      },
    });

    mocks.fetchTvSeasonDetails.mockResolvedValue({
      data: {
        season_number: 5,
        episodes: [
          { id: 1, episode_number: 1, name: "Released Ep", air_date: "2025-11-26" },
          { id: 2, episode_number: 2, name: "Future Ep", air_date: "2099-01-01" },
          { id: 3, episode_number: 3, name: "Invalid Date Ep", air_date: "not-a-date" },
        ],
      },
    });

    render(
      <MemoryRouter initialEntries={["/tv/66732"]}>
        <Routes>
          <Route path="/tv/:tmdbId" element={<MovieDetailsPage mediaType="tv" />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText("Released Ep")).toBeTruthy();
    expect(screen.getByText("Future Ep")).toBeTruthy();
    expect(screen.getByText("Invalid Date Ep")).toBeTruthy();

    const markButtons = screen.getAllByRole("button", { name: "Mark Watched" });
    expect(markButtons).toHaveLength(1);
    expect(markButtons[0].disabled).toBe(false);

    const unreleasedButtons = screen.getAllByRole("button", { name: "Unreleased" });
    expect(unreleasedButtons).toHaveLength(2);
    expect(unreleasedButtons[0].disabled).toBe(true);
    expect(unreleasedButtons[1].disabled).toBe(true);
  });
});
