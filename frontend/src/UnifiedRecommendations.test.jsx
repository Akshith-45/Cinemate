import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { invalidateCache, resetRequestMetrics, runCachedGet } from "./api/requestCache";
import MovieDetailsPage from "./pages/MovieDetailsPage";

vi.mock("./context/AuthContext", () => ({
  useAuth: () => ({ isAuthenticated: false, user: null }),
}));

vi.mock("./components/MovieReviewsSection", () => ({
  default: () => <div data-testid="reviews-mock" />,
}));

vi.mock("./components/MovieActivityControls", () => ({
  default: () => <div data-testid="activity-mock" />,
}));

vi.mock("./components/AddToCollectionModal", () => ({
  default: () => null,
}));

function makeJsonResponse(body) {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Unified recommendation loading, skeletons, SWR cache, and rapid navigation", () => {
  beforeEach(() => {
    invalidateCache();
    resetRequestMetrics();
    vi.restoreAllMocks();
  });

  it("renders matching skeleton while pending and gracefully hides when empty or failed", async () => {
    let resolveRec;
    const recPromise = new Promise((resolve) => {
      resolveRec = resolve;
    });

    vi.spyOn(globalThis, "fetch").mockImplementation((url) => {
      const s = String(url);
      if (s.includes("/catalog/intelligent-similar")) {
        return recPromise;
      }
      if (s.includes("/movies/256040/watch-providers")) {
        return Promise.resolve(makeJsonResponse({ data: { country: "IN", categories: {} } }));
      }
      return Promise.resolve(
        makeJsonResponse({
          data: {
            id: 256040,
            title: "Baahubali: The Beginning",
            release_date: "2015-07-10",
            overview: "Epic action.",
            credits: { cast: [], crew: [] },
            videos: { results: [] },
            similar: { results: [] },
          },
        })
      );
    });

    render(
      <MemoryRouter initialEntries={["/movies/256040"]}>
        <Routes>
          <Route path="/movies/:tmdbId" element={<MovieDetailsPage mediaType="movie" />} />
        </Routes>
      </MemoryRouter>
    );

    const skeleton = await screen.findByTestId("unified-rec-skeleton");
    expect(skeleton).toBeTruthy();
    expect(screen.queryByText(/loading recommendations/i)).toBeNull();
    expect(screen.queryByText(/no similar titles found/i)).toBeNull();

    resolveRec(makeJsonResponse({ data: { items: [], sections: [], total_items: 0 } }));

    await waitFor(() => {
      expect(screen.queryByTestId("unified-rec-skeleton")).toBeNull();
    });
    expect(screen.queryByText("Recommended For You Next")).toBeNull();
    expect(screen.getByRole("heading", { name: "Baahubali: The Beginning" })).toBeTruthy();
  });

  it("ignores stale responses during rapid navigation between movies", async () => {
    let resolveFirst;
    const firstPromise = new Promise((resolve) => {
      resolveFirst = resolve;
    });

    vi.spyOn(globalThis, "fetch").mockImplementation((url) => {
      const s = String(url);
      if (s.includes("tmdb_id=256040")) {
        return firstPromise;
      }
      if (s.includes("tmdb_id=299536")) {
        return Promise.resolve(
          makeJsonResponse({
            data: {
              items: [
                {
                  tmdb_id: 299534,
                  media_type: "movie",
                  title: "Avengers: Endgame",
                  release_date: "2019-04-24",
                  relationship_type: "direct_sequel",
                  relationship_label: "Direct Sequel",
                  explanation: "Direct sequel to Avengers: Infinity War.",
                },
              ],
              sections: [],
              total_items: 1,
            },
          })
        );
      }
      if (s.includes("/watch-providers")) {
        return Promise.resolve(makeJsonResponse({ data: { country: "IN", categories: {} } }));
      }
      const isSecond = s.includes("/movies/299536");
      return Promise.resolve(
        makeJsonResponse({
          data: {
            id: isSecond ? 299536 : 256040,
            title: isSecond ? "Avengers: Infinity War" : "Baahubali: The Beginning",
            release_date: "2018-04-25",
            credits: { cast: [], crew: [] },
            videos: { results: [] },
            similar: { results: [] },
          },
        })
      );
    });

    function NavHarness() {
      const navigate = useNavigate();
      return (
        <div>
          <button type="button" onClick={() => navigate("/movies/299536")}>
            Go Next
          </button>
          <Routes>
            <Route path="/movies/:tmdbId" element={<MovieDetailsPage mediaType="movie" />} />
          </Routes>
        </div>
      );
    }

    render(
      <MemoryRouter initialEntries={["/movies/256040"]}>
        <NavHarness />
      </MemoryRouter>
    );

    fireEvent.click(screen.getByRole("button", { name: "Go Next" }));

    await waitFor(() => {
      expect(screen.getByText("Avengers: Endgame")).toBeTruthy();
    });

    // Resolve stale first movie late -> must not overwrite Avengers: Endgame
    resolveFirst(
      makeJsonResponse({
        data: {
          items: [
            {
              tmdb_id: 350312,
              media_type: "movie",
              title: "Baahubali 2: The Conclusion",
              release_date: "2017-04-28",
              relationship_type: "direct_sequel",
              relationship_label: "Direct Sequel",
              explanation: "Stale item.",
            },
          ],
          sections: [],
        },
      })
    );

    await waitFor(() => {
      expect(screen.getByText("Avengers: Endgame")).toBeTruthy();
    });
    expect(screen.queryByText("Baahubali 2: The Conclusion")).toBeNull();
  });

  it("supports stale-while-revalidate caching with background refresh", async () => {
    let callCount = 0;
    const fetcher = vi.fn(async () => {
      callCount += 1;
      return { version: callCount };
    });

    const first = await runCachedGet("swr:test", fetcher, { ttlMs: 1, staleTtlMs: 5000 });
    expect(first).toEqual({ version: 1 });

    await new Promise((r) => setTimeout(r, 15));

    let revalidated = null;
    const second = await runCachedGet("swr:test", fetcher, {
      ttlMs: 1,
      staleTtlMs: 5000,
      onRevalidate: (fresh) => {
        revalidated = fresh;
      },
    });
    expect(second).toEqual({ version: 1 });

    await waitFor(() => {
      expect(revalidated).toEqual({ version: 2 });
    });
  });

  it("displays error state with working Retry button on recommendation failure and recovers", async () => {
    let recAttempt = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation((url) => {
      const s = String(url);
      if (s.includes("/catalog/intelligent-similar")) {
        recAttempt += 1;
        if (recAttempt === 1) {
          return Promise.resolve(
            new Response(JSON.stringify({ message: "Recommendation timeout" }), {
              status: 503,
              headers: { "Content-Type": "application/json" },
            })
          );
        }
        return Promise.resolve(
          makeJsonResponse({
            data: {
              items: [
                {
                  tmdb_id: 693134,
                  media_type: "movie",
                  title: "Dune: Part Two",
                  release_date: "2024-03-01",
                  relationship_type: "prequel",
                  relationship_label: "Earlier Installment",
                  explanation: "Direct predecessor in Dune Collection.",
                },
              ],
              sections: [],
              total_items: 1,
            },
          })
        );
      }
      if (s.includes("/watch-providers")) {
        return Promise.resolve(makeJsonResponse({ data: { country: "IN", categories: {} } }));
      }
      return Promise.resolve(
        makeJsonResponse({
          data: {
            id: 1170608,
            title: "Dune: Part Three",
            release_date: "2026-12-15",
            credits: { cast: [], crew: [] },
            videos: { results: [] },
            similar: { results: [] },
          },
        })
      );
    });

    render(
      <MemoryRouter initialEntries={["/movies/1170608"]}>
        <Routes>
          <Route path="/movies/:tmdbId" element={<MovieDetailsPage mediaType="movie" />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.queryByTestId("unified-rec-skeleton")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Dune: Part Two")).toBeTruthy();
  });
});
