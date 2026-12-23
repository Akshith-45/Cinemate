import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import GenreDiscoveryPage from "./pages/GenreDiscoveryPage";

const mocks = vi.hoisted(() => ({
  fetchMovieGenres: vi.fn(),
  fetchTvGenres: vi.fn(),
  discoverMovies: vi.fn(),
  discoverTv: vi.fn(),
}));

vi.mock("./api/movieApi", async () => {
  const actual = await vi.importActual("./api/movieApi");
  return {
    ...actual,
    fetchMovieGenres: mocks.fetchMovieGenres,
    fetchTvGenres: mocks.fetchTvGenres,
    discoverMovies: mocks.discoverMovies,
    discoverTv: mocks.discoverTv,
  };
});

describe("GenreDiscoveryPage genre & sort filtering", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.fetchMovieGenres.mockResolvedValue({
      data: {
        genres: [
          { id: 12, name: "Adventure" },
          { id: 16, name: "Animation" },
        ],
      },
    });
    mocks.fetchTvGenres.mockResolvedValue({
      data: {
        genres: [{ id: 16, name: "Animation" }],
      },
    });
    mocks.discoverMovies.mockImplementation(async ({ genre_ids, sort_by }) => {
      if (String(genre_ids) === "16") {
        return { data: { page: 1, total_pages: 1, results: [{ id: 901, title: "Wildwood", release_date: "2025-01-01" }] } };
      }
      if (sort_by === "vote_average.desc") {
        return { data: { page: 1, total_pages: 1, results: [{ id: 902, title: "The Lord of the Rings", release_date: "2003-12-17" }] } };
      }
      return { data: { page: 1, total_pages: 1, results: [{ id: 903, title: "Dune: Part Three", release_date: "2026-12-18" }] } };
    });
    mocks.discoverTv.mockResolvedValue({
      data: { page: 1, total_pages: 1, results: [{ id: 801, name: "Doraemon", first_air_date: "2005-04-15" }] },
    });
  });

  afterEach(() => {
    cleanup();
  });

  it("updates API params and rendered titles when switching genres, sort order, and TV shows", async () => {
    render(
      <MemoryRouter initialEntries={["/genres"]}>
        <Routes>
          <Route path="/genres" element={<GenreDiscoveryPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText("Dune: Part Three")).toBeTruthy();
    expect(mocks.discoverMovies).toHaveBeenCalledWith(
      expect.objectContaining({ page: 1, genre_ids: "12", sort_by: "popularity.desc" }),
      expect.any(Object)
    );

    fireEvent.click(screen.getByRole("button", { name: "Animation" }));
    expect(await screen.findByText("Wildwood")).toBeTruthy();
    expect(screen.queryByText("Dune: Part Three")).toBeNull();
    expect(mocks.discoverMovies).toHaveBeenCalledWith(
      expect.objectContaining({ page: 1, genre_ids: "16", sort_by: "popularity.desc" }),
      expect.any(Object)
    );

    fireEvent.click(screen.getByRole("button", { name: "Adventure" }));
    expect(await screen.findByText("Dune: Part Three")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Sort genre titles"), { target: { value: "vote_average.desc" } });
    expect(await screen.findByText("The Lord of the Rings")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "TV Shows" }));
    expect(await screen.findByText("Doraemon")).toBeTruthy();
    await waitFor(() => {
      expect(mocks.discoverTv).toHaveBeenCalledWith(
        expect.objectContaining({ page: 1, genre_ids: "16", sort_by: "vote_average.desc" }),
        expect.any(Object)
      );
    });
  });

  it("does not flash empty state while genres are still loading", () => {
    mocks.fetchMovieGenres.mockReturnValue(new Promise(() => {}));
    render(
      <MemoryRouter initialEntries={["/genres"]}>
        <Routes>
          <Route path="/genres" element={<GenreDiscoveryPage />} />
        </Routes>
      </MemoryRouter>
    );
    expect(screen.queryByText("No titles found for this genre.")).toBeNull();
  });
});
