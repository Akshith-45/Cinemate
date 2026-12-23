import { StrictMode } from "react";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

import { ApiError } from "./api/client";
import {
  discoverMovies,
  fetchMediaSummary,
  fetchMovieDetails,
  fetchTvDetails,
  getTmdbImageUrl,
  resolveProviderLogoUrl,
} from "./api/movieApi";
import {
  getRequestMetrics,
  invalidateCache,
  resetRequestMetrics,
} from "./api/requestCache";
import MovieCard from "./components/MovieCard";
import { AuthProvider } from "./context/AuthContext";
import DiscoverPage from "./pages/DiscoverPage";
import MovieDetailsPage, { sanitizeExternalUrl } from "./pages/MovieDetailsPage";

function jsonResponse(data, { status = 200, headers = {} } = {}) {
  const hdrs = new Map(Object.entries(headers).map(([k, v]) => [k.toLowerCase(), String(v)]));
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: {
      get: (name) => hdrs.get(String(name).toLowerCase()) ?? null,
    },
    text: async () => JSON.stringify(data),
  };
}

function makeDefaultFetchMock() {
  const calls = [];
  const fetchMock = vi.fn(async (url) => {
    const path = String(url).replace(/^https?:\/\/[^/]+\/api/, "");
    calls.push(path);

    if (path === "/auth/me") {
      return jsonResponse({ success: false, status: "error", error: { code: "UNAUTHORIZED" } }, { status: 401 });
    }
    if (path.startsWith("/movies/genres")) {
      return jsonResponse({
        success: true,
        data: { genres: [{ id: 18, name: "Drama" }, { id: 28, name: "Action" }] },
      });
    }
    if (
      path.startsWith("/movies/trending") ||
      path.startsWith("/movies/popular") ||
      path.startsWith("/movies/now-playing") ||
      path.startsWith("/movies/upcoming") ||
      path.startsWith("/movies/discover") ||
      path.startsWith("/movies/search")
    ) {
      return jsonResponse({
        success: true,
        data: {
          page: 1,
          total_pages: 1,
          results: [
            {
              id: 550,
              title: "Fight Club",
              release_date: "1999-10-15",
              poster_path: "/fc.jpg",
              genre_ids: [18],
            },
          ],
        },
      });
    }
    if (path.startsWith("/movies/550/watch-providers")) {
      const urlObj = new URL(`http://localhost${path}`);
      const country = urlObj.searchParams.get("country") || "IN";
      if (country === "DE") {
        return jsonResponse({
          success: true,
          data: {
            tmdb_id: 550,
            media_type: "movie",
            country: "DE",
            region: "DE",
            available: false,
            total_count: 0,
            tmdb_link: null,
            providers: { subscription: [], free: [], free_with_ads: [], rent: [], buy: [] },
            results: {},
            attribution: { watchmode: { used: false } },
          },
        });
      }
      if (country === "US") {
        return jsonResponse({
          success: true,
          data: {
            tmdb_id: 550,
            media_type: "movie",
            country: "US",
            region: "US",
            available: true,
            total_count: 5,
            tmdb_link: null,
            attribution: {
              watchmode: {
                used: true,
                required: true,
                text: "Streaming data powered by Watchmode",
                url: "https://www.watchmode.com",
              },
            },
            providers: {
              subscription: [
                {
                  provider_id: 8,
                  provider_name: "Netflix",
                  logo_path: "/nf.jpg",
                  category: "subscription",
                  destination_url: "https://www.netflix.com/title/26004747",
                },
              ],
              free: [
                {
                  provider_id: 73,
                  provider_name: "Tubi",
                  logo_path: "/tb.jpg",
                  category: "free",
                  destination_url: "https://tubitv.com/movies/550",
                },
              ],
              free_with_ads: [
                {
                  provider_id: 300,
                  provider_name: "Pluto TV",
                  logo_path: "/pt.jpg",
                  category: "free_with_ads",
                  destination_url: "https://pluto.tv/en/on-demand/movies/fight-club",
                },
              ],
              rent: [
                {
                  provider_id: 2,
                  provider_name: "Apple TV",
                  logo_path: "/ap.jpg",
                  category: "rent",
                  destination_url: "https://tv.apple.com/us/movie/fight-club/umc.cmc.123",
                },
              ],
              buy: [
                {
                  provider_id: 3,
                  provider_name: "Google Play",
                  logo_path: "/gp.jpg",
                  category: "buy",
                  destination_url: "https://play.google.com/store/movies/details/Fight_Club?id=fc",
                },
              ],
            },
          },
        });
      }
      return jsonResponse({
        success: true,
        data: {
          tmdb_id: 550,
          media_type: "movie",
          country: "IN",
          region: "IN",
          available: true,
          total_count: 3,
          tmdb_link: null,
          attribution: {
            watchmode: {
              used: true,
              required: true,
              text: "Streaming data powered by Watchmode",
              url: "https://www.watchmode.com",
            },
          },
          providers: {
            subscription: [
              {
                provider_id: 122,
                provider_name: "JioHotstar",
                logo_path: "/hs.jpg",
                category: "subscription",
                destination_url: "https://www.hotstar.com/in/movies/fight-club/1770000926",
              },
              {
                provider_id: 8,
                provider_name: "Netflix",
                logo_path: "/nf.jpg",
                category: "subscription",
                destination_url: "https://www.netflix.com/title/26004747",
              },
            ],
            free: [],
            free_with_ads: [
              {
                provider_id: 501,
                provider_name: "MiniTV",
                logo_path: "/mt.jpg",
                category: "free_with_ads",
                destination_url: "https://www.amazon.in/minitv/tp/fight-club",
              },
            ],
            rent: [],
            buy: [],
          },
        },
      });
    }
    if (path.startsWith("/tv/1399/watch-providers")) {
      return jsonResponse({
        success: true,
        data: {
          tmdb_id: 1399,
          media_type: "tv",
          country: "IN",
          region: "IN",
          available: true,
          total_count: 1,
          tmdb_link: null,
          attribution: {
            watchmode: {
              used: true,
              required: true,
              text: "Streaming data powered by Watchmode",
              url: "https://www.watchmode.com",
            },
          },
          providers: {
            subscription: [
              {
                provider_id: 2336,
                provider_name: "JioCinema",
                logo_path: "/jc.jpg",
                category: "subscription",
                destination_url: "https://www.jiocinema.com/tv-shows/game-of-thrones/3742599",
              },
            ],
            free: [],
            free_with_ads: [],
            rent: [],
            buy: [],
          },
        },
      });
    }
    if (path.startsWith("/movies/550")) {
      return jsonResponse({
        success: true,
        data: {
          id: 550,
          title: "Fight Club",
          release_date: "1999-10-15",
          runtime: 139,
          overview: "An insomniac office worker forms an underground club.",
          genres: [{ id: 18, name: "Drama" }],
          credits: { cast: [{ id: 819, name: "Edward Norton", character: "The Narrator" }], crew: [] },
          videos: { results: [] },
          similar: { results: [] },
        },
      });
    }
    if (path.startsWith("/tv/1399")) {
      return jsonResponse({
        success: true,
        data: {
          id: 1399,
          name: "Game of Thrones",
          first_air_date: "2011-04-17",
          episode_run_time: [60],
          overview: "Noble families vie for control of the Iron Throne.",
          genres: [{ id: 18, name: "Drama" }],
          credits: { cast: [], crew: [] },
          videos: { results: [] },
          similar: { results: [] },
        },
      });
    }
    if (path.startsWith("/tv/550")) {
      return jsonResponse({
        success: true,
        data: { id: 550, name: "Show 550", first_air_date: "2020-01-01" },
      });
    }
    return jsonResponse({ success: true, data: {} });
  });
  return { fetchMock, calls };
}

describe("CineMate Frontend API Optimisation & Where to Watch", () => {
  beforeEach(() => {
    invalidateCache();
    resetRequestMetrics();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it("renders 12 identical MovieCard instances under StrictMode with ONLY 1 network request", async () => {
    const { fetchMock, calls } = makeDefaultFetchMock();
    globalThis.fetch = fetchMock;

    render(
      <StrictMode>
        <MemoryRouter>
          <div>
            {Array.from({ length: 12 }).map((_, idx) => (
              <MovieCard key={idx} tmdbId={550} mediaType="movie" />
            ))}
          </div>
        </MemoryRouter>
      </StrictMode>
    );

    const titles = await screen.findAllByText("Fight Club");
    expect(titles).toHaveLength(12);
    expect(calls.filter((p) => p.includes("/movies/550"))).toHaveLength(1);
    expect(getRequestMetrics().networkRequests).toBe(1);
    expect(getRequestMetrics().dedupHits + getRequestMetrics().cacheHits).toBeGreaterThanOrEqual(11);
  });

  it("keeps movie and TV cache keys isolated for the same tmdb_id during concurrent requests", async () => {
    const { fetchMock, calls } = makeDefaultFetchMock();
    globalThis.fetch = fetchMock;

    const [m1, m2, t1, t2] = await Promise.all([
      fetchMediaSummary(550, { mediaType: "movie" }),
      fetchMediaSummary(550, { mediaType: "movie" }),
      fetchMediaSummary(550, { mediaType: "tv" }),
      fetchMediaSummary(550, { mediaType: "tv" }),
    ]);

    expect(m1.title).toBe("Fight Club");
    expect(m2.title).toBe("Fight Club");
    expect(t1.name).toBe("Show 550");
    expect(t2.name).toBe("Show 550");
    expect(calls.filter((p) => p.startsWith("/movies/550"))).toHaveLength(1);
    expect(calls.filter((p) => p.startsWith("/tv/550"))).toHaveLength(1);
  });

  it("reuses shared cache across DiscoverPage, MovieDetailsPage, and back-and-forth navigation in StrictMode", async () => {
    const { fetchMock, calls } = makeDefaultFetchMock();
    globalThis.fetch = fetchMock;

    function NavHelper() {
      const navigate = useNavigate();
      return (
        <div>
          <button type="button" onClick={() => navigate("/movies/550")}>
            Go Movie
          </button>
          <button type="button" onClick={() => navigate("/")}>
            Go Discover
          </button>
        </div>
      );
    }

    render(
      <StrictMode>
        <AuthProvider>
          <MemoryRouter initialEntries={["/"]}>
            <NavHelper />
            <Routes>
              <Route path="/" element={<DiscoverPage />} />
              <Route path="/movies/:tmdbId" element={<MovieDetailsPage mediaType="movie" />} />
            </Routes>
          </MemoryRouter>
        </AuthProvider>
      </StrictMode>
    );

    await screen.findAllByText("Fight Club");

    // 1 /auth/me + 6 discovery endpoints (movie genres, tv genres, trending, popular, now-playing, upcoming)
    const discoverMovieCalls = calls.filter((p) => p.startsWith("/movies"));
    expect(discoverMovieCalls).toHaveLength(6);
    expect(calls.filter((p) => p === "/auth/me")).toHaveLength(1);

    // Navigate to details page -> makes 3 deduplicated movie calls (details+append, watch-providers, reviews)
    fireEvent.click(screen.getByText("Go Movie"));
    await screen.findByText("Netflix");
    const callsAfterFirstDetails = calls.filter((p) => p.startsWith("/movies")).length;
    expect(callsAfterFirstDetails).toBe(9);

    // Navigate back to Discover and back to Details -> 0 extra movie requests!
    fireEvent.click(screen.getByText("Go Discover"));
    await screen.findAllByText("Fight Club");
    fireEvent.click(screen.getByText("Go Movie"));
    await screen.findByText("Netflix");
    expect(calls.filter((p) => p.startsWith("/movies")).length).toBe(9);
  });

  it("debounces search and year typing without firing mid-keystroke requests", async () => {
    vi.useFakeTimers();
    const { fetchMock, calls } = makeDefaultFetchMock();
    globalThis.fetch = fetchMock;

    render(
      <MemoryRouter>
        <DiscoverPage />
      </MemoryRouter>
    );

    await act(async () => {
      await vi.advanceTimersByTimeAsync(10);
    });
    const baselineCount = calls.filter((p) => p.startsWith("/movies/search")).length;
    expect(baselineCount).toBe(0);

    const searchInput = screen.getByRole("searchbox");
    const yearInput = screen.getByLabelText("Filter by release year");

    fireEvent.change(searchInput, { target: { value: "Inc" } });
    fireEvent.change(yearInput, { target: { value: "20" } });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(150);
    });
    fireEvent.change(searchInput, { target: { value: "Inception" } });
    fireEvent.change(yearInput, { target: { value: "2010" } });

    // Before 350ms passes, zero search calls made
    expect(calls.filter((p) => p.startsWith("/movies/search"))).toHaveLength(0);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(400);
    });

    const searchCalls = calls.filter((p) => p.startsWith("/movies/search"));
    expect(searchCalls).toHaveLength(1);
    expect(searchCalls[0]).toContain("query=Inception");
    expect(searchCalls[0]).toContain("year=2010");
  });

  it("handles HTTP 429 Retry-After with cooldown and no retry loops", async () => {
    const fetch429 = vi.fn(async () =>
      jsonResponse(
        {
          success: false,
          message: "Too many requests. Please wait before trying again.",
          error: { code: "RATE_LIMIT_EXCEEDED", details: { retry_after_seconds: 12 } },
        },
        { status: 429, headers: { "Retry-After": "12" } }
      )
    );
    globalThis.fetch = fetch429;

    await expect(discoverMovies({ page: 1 })).rejects.toMatchObject({
      status: 429,
      retryAfter: 12,
    });
    // Immediate repeat during cooldown does NOT hammer backend again
    await expect(discoverMovies({ page: 1 })).rejects.toBeInstanceOf(ApiError);
    expect(fetch429).toHaveBeenCalledTimes(1);
    expect(getRequestMetrics().cooldownBlocks).toBe(1);
  });

  it("renders direct streaming links defaulting to India (IN), supports US/TV, and blocks intermediaries/placeholders", async () => {
    const { fetchMock } = makeDefaultFetchMock();
    globalThis.fetch = fetchMock;

    // 1. Default country is India (IN) with Watchmode direct URLs & attribution
    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/movies/550"]}>
          <Routes>
            <Route path="/movies/:tmdbId" element={<MovieDetailsPage mediaType="movie" />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    const hotstarLink = await screen.findByRole("link", { name: "Watch Fight Club on JioHotstar" });
    expect(hotstarLink.getAttribute("href")).toBe(
      "https://www.hotstar.com/in/movies/fight-club/1770000926"
    );
    expect(hotstarLink.getAttribute("target")).toBe("_blank");
    expect(hotstarLink.getAttribute("rel")).toContain("noopener");
    expect(screen.getByRole("heading", { name: "Where to Watch (IN)" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Watchmode" }).getAttribute("href")).toBe(
      "https://www.watchmode.com"
    );

    // Switch to US -> shows all 5 categories with direct platform URLs (never TMDB/JustWatch)
    const countrySelect = screen.getByLabelText("Select country for streaming availability");
    fireEvent.change(countrySelect, { target: { value: "US" } });
    const netflixLink = await screen.findByRole("link", { name: "Watch Fight Club on Netflix" });
    expect(netflixLink.getAttribute("href")).toBe("https://www.netflix.com/title/26004747");
    expect(screen.getByRole("link", { name: "Watch Fight Club on Tubi" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Watch Fight Club on Pluto TV" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Watch Fight Club on Apple TV" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Watch Fight Club on Google Play" })).toBeTruthy();

    // Switch to DE -> empty state shown
    fireEvent.change(countrySelect, { target: { value: "DE" } });
    await screen.findByText(/No subscription, free, rental, or purchase providers listed for DE/);

    // 2. TV Show route (/tv/1399) -> defaults to IN and shows direct Indian TV streaming URL
    cleanup();
    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/tv/1399"]}>
          <Routes>
            <Route path="/tv/:tmdbId" element={<MovieDetailsPage mediaType="tv" />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );
    const jioLink = await screen.findByRole("link", { name: "Watch Game of Thrones on JioCinema" });
    expect(jioLink.getAttribute("href")).toBe(
      "https://www.jiocinema.com/tv-shows/game-of-thrones/3742599"
    );

    // 3. Reject TMDB/JustWatch intermediaries, placeholders, and generic homepages
    expect(sanitizeExternalUrl("javascript:alert(1)")).toBeNull();
    expect(sanitizeExternalUrl("Deeplinks available for paid plans only.")).toBeNull();
    expect(sanitizeExternalUrl("https://www.netflix.com/")).toBeNull();
    expect(sanitizeExternalUrl("https://www.themoviedb.org/movie/550/watch?locale=IN")).toBeNull();
    expect(sanitizeExternalUrl("https://www.justwatch.com/in/movie/fight-club")).toBeNull();
    expect(sanitizeExternalUrl("https://www.hotstar.com/in/movies/fight-club/1770000926")).toBe(
      "https://www.hotstar.com/in/movies/fight-club/1770000926"
    );
  });

  it("renders non-clickable provider pill with unavailable label when direct URL is missing or intermediary", async () => {
    const fetchNoUrl = vi.fn(async (url) => {
      const path = String(url).replace(/^https?:\/\/[^/]+\/api/, "");
      if (path === "/auth/me") return jsonResponse({}, { status: 401 });
      if (path.startsWith("/movies/777/watch-providers")) {
        return jsonResponse({
          success: true,
          data: {
            tmdb_id: 777,
            media_type: "movie",
            country: "IN",
            available: true,
            total_count: 1,
            tmdb_link: null,
            providers: {
              subscription: [
                {
                  provider_id: 8,
                  provider_name: "Netflix",
                  logo_path: "/nf.jpg",
                  category: "subscription",
                  destination_url: "https://www.themoviedb.org/movie/777/watch?locale=IN",
                },
              ],
              free: [],
              free_with_ads: [],
              rent: [],
              buy: [],
            },
          },
        });
      }
      if (path.startsWith("/movies/777")) {
        return jsonResponse({
          success: true,
          data: {
            id: 777,
            title: "Linkless Movie",
            release_date: "2023-01-01",
            credits: { cast: [], crew: [] },
            videos: { results: [] },
            similar: { results: [] },
          },
        });
      }
      return jsonResponse({ success: true, data: {} });
    });
    globalThis.fetch = fetchNoUrl;

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/movies/777"]}>
          <Routes>
            <Route path="/movies/:tmdbId" element={<MovieDetailsPage mediaType="movie" />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    const netflixText = await screen.findByText("Netflix");
    expect(netflixText.closest("a")).toBeNull();
    expect(netflixText.closest(".provider-pill")?.getAttribute("aria-disabled")).toBe("true");
    expect(screen.getByText("Direct link unavailable")).toBeTruthy();
  });

  it("displays TMDB attribution without Watchmode link during automatic TMDB fallback", async () => {
    const fetchTmdbFallback = vi.fn(async (url) => {
      const path = String(url).replace(/^https?:\/\/[^/]+\/api/, "");
      if (path === "/auth/me") return jsonResponse({}, { status: 401 });
      if (path.startsWith("/movies/888/watch-providers")) {
        return jsonResponse({
          success: true,
          data: {
            tmdb_id: 888,
            media_type: "movie",
            country: "IN",
            available: true,
            total_count: 1,
            tmdb_link: null,
            selected_source: "tmdb",
            sources_used: ["tmdb"],
            fallback: {
              triggered: true,
              reason: "quota_exhausted",
              primary_source: "watchmode",
              active_source: "tmdb",
            },
            attribution: {
              watchmode: { used: false, required: false },
              tmdb: {
                used: true,
                required: true,
                text: "Streaming availability and provider logos via TMDB",
                url: "https://www.themoviedb.org",
              },
            },
            providers: {
              subscription: [
                {
                  provider_id: 122,
                  provider_name: "JioHotstar",
                  logo_path: "/jh.jpg",
                  category: "subscription",
                  destination_url: null,
                  direct_link_available: false,
                  source: "tmdb",
                },
              ],
              free: [],
              free_with_ads: [],
              rent: [],
              buy: [],
            },
          },
        });
      }
      if (path.startsWith("/movies/888")) {
        return jsonResponse({
          success: true,
          data: {
            id: 888,
            title: "Fallback Title",
            release_date: "2024-05-01",
            credits: { cast: [], crew: [] },
            videos: { results: [] },
            similar: { results: [] },
          },
        });
      }
      return jsonResponse({ success: true, data: {} });
    });
    globalThis.fetch = fetchTmdbFallback;

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/movies/888"]}>
          <Routes>
            <Route path="/movies/:tmdbId" element={<MovieDetailsPage mediaType="movie" />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    const providerLabel = await screen.findByText("JioHotstar");
    expect(providerLabel.closest("a")).toBeNull();
    expect(screen.getByText("Direct link unavailable")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Watchmode" })).toBeNull();
    expect(screen.getByRole("link", { name: "TMDB" }).getAttribute("href")).toBe(
      "https://www.themoviedb.org"
    );
  });

  it("renders Watchmode/TMDB logos safely and swaps broken/missing logos to local fallback icon even without direct URL", async () => {
    // 1. Validate URL resolver supports absolute Watchmode CDN URLs and relative TMDB paths, rejecting bad URLs
    expect(
      getTmdbImageUrl("https://cdn.watchmode.com/provider_logos/netflix_100px.png", "w92")
    ).toBe("https://cdn.watchmode.com/provider_logos/netflix_100px.png");
    expect(getTmdbImageUrl("/rK1KljqmbvO9HQa1PBFLILWah72.png", "w92")).toBe(
      "https://image.tmdb.org/t/p/w92/rK1KljqmbvO9HQa1PBFLILWah72.png"
    );
    expect(getTmdbImageUrl("javascript:alert(1)", "w92")).toBeNull();
    expect(
      resolveProviderLogoUrl({
        logo_url: "https://cdn.watchmode.com/provider_logos/prime_video_100px.png",
        logo_path: "/fallback.png",
      })
    ).toBe("https://cdn.watchmode.com/provider_logos/prime_video_100px.png");

    const fetchLogosTest = vi.fn(async (url) => {
      const path = String(url).replace(/^https?:\/\/[^/]+\/api/, "");
      if (path === "/auth/me") return jsonResponse({}, { status: 401 });
      if (path.startsWith("/movies/909/watch-providers")) {
        return jsonResponse({
          success: true,
          data: {
            tmdb_id: 909,
            media_type: "movie",
            country: "IN",
            available: true,
            total_count: 3,
            selected_source: "watchmode",
            sources_used: ["watchmode"],
            attribution: {
              watchmode: { used: true, required: true, url: "https://www.watchmode.com" },
              tmdb: { used: true, required: true, url: "https://www.themoviedb.org" },
            },
            providers: {
              subscription: [
                {
                  provider_id: 203,
                  canonical_id: "netflix",
                  provider_name: "Netflix",
                  logo_url: "https://cdn.watchmode.com/provider_logos/netflix_100px.png",
                  category: "subscription",
                  destination_url: "https://www.netflix.com/title/909",
                },
                {
                  provider_id: 450,
                  canonical_id: "zee5",
                  provider_name: "Zee5",
                  logo_path: "/zee5_logo.png",
                  category: "subscription",
                  destination_url: null,
                },
                {
                  provider_id: 9902,
                  canonical_id: "indie",
                  provider_name: "IndieStream",
                  logo_url: "javascript:alert(1)",
                  logo_path: null,
                  category: "subscription",
                  destination_url: null,
                },
              ],
              free: [],
              free_with_ads: [],
              rent: [],
              buy: [],
            },
          },
        });
      }
      if (path.startsWith("/movies/909")) {
        return jsonResponse({
          success: true,
          data: {
            id: 909,
            title: "Logo Coverage Film",
            release_date: "2025-01-01",
            credits: { cast: [], crew: [] },
            videos: { results: [] },
            similar: { results: [] },
          },
        });
      }
      return jsonResponse({ success: true, data: {} });
    });
    globalThis.fetch = fetchLogosTest;

    const { container } = render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/movies/909"]}>
          <Routes>
            <Route path="/movies/:tmdbId" element={<MovieDetailsPage mediaType="movie" />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    const netflixImg = await screen.findByAltText("Netflix");
    expect(netflixImg.getAttribute("src")).toBe(
      "https://cdn.watchmode.com/provider_logos/netflix_100px.png"
    );

    // Non-clickable Zee5 (no direct URL) still displays its TMDB fallback logo
    const zee5Img = screen.getByAltText("Zee5");
    expect(zee5Img.getAttribute("src")).toBe("https://image.tmdb.org/t/p/w92/zee5_logo.png");
    expect(zee5Img.closest("a")).toBeNull();

    // Invalid logo URL renders consistent local SVG fallback icon immediately
    expect(container.querySelectorAll(".provider-logo-fallback")).toHaveLength(1);

    // Trigger broken-image error on Netflix <img> -> seamlessly swaps to local SVG fallback icon
    fireEvent.error(netflixImg);
    await waitFor(() => {
      expect(screen.queryByAltText("Netflix")).toBeNull();
      expect(container.querySelectorAll(".provider-logo-fallback")).toHaveLength(2);
    });
  });

  it("uses 25s cold-start timeout for trending and theatrical spotlight requests", async () => {
    const { fetchMock } = makeDefaultFetchMock();
    globalThis.fetch = fetchMock;
    const timeoutSpy = vi.spyOn(window, "setTimeout");

    const { fetchTrending, fetchTheatricalSpotlight } = await import("./api/movieApi");
    await fetchTrending({ media_type: "movie", time_window: "day", page: 1 });
    await fetchTheatricalSpotlight({ region: "IN" });

    const recordedDelays = timeoutSpy.mock.calls.map((c) => c[1]);
    expect(recordedDelays.filter((ms) => ms === 25000).length).toBeGreaterThanOrEqual(2);
  });
});
