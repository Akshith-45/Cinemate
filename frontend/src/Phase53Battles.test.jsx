import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import QuizLobbyPage from "./pages/QuizLobbyPage";
import QuizRoomPage from "./pages/QuizRoomPage";

const mocks = vi.hoisted(() => ({
  fetchMyQuizRooms: vi.fn(),
  createQuizRoom: vi.fn(),
  joinQuizByCode: vi.fn(),
  fetchQuizRoom: vi.fn(),
  startQuizRoom: vi.fn(),
  submitQuizAnswer: vi.fn(),
  searchMovies: vi.fn(),
  fetchUserFollowing: vi.fn(),
}));

vi.mock("./context/AuthContext", () => ({
  useAuth: () => ({
    isAuthenticated: true,
    user: { id: "u1", username: "aarav", display_name: "Aarav" },
  }),
}));

vi.mock("./api/quizApi", () => ({
  fetchMyQuizRooms: mocks.fetchMyQuizRooms,
  createQuizRoom: mocks.createQuizRoom,
  joinQuizByCode: mocks.joinQuizByCode,
  fetchQuizRoom: mocks.fetchQuizRoom,
  joinQuizRoom: vi.fn(),
  startQuizRoom: mocks.startQuizRoom,
  submitQuizAnswer: mocks.submitQuizAnswer,
  advanceQuizRound: vi.fn(),
  cancelQuizRoom: vi.fn(),
  rematchQuizRoom: vi.fn(),
}));

vi.mock("./api/movieApi", async () => {
  const actual = await vi.importActual("./api/movieApi");
  return { ...actual, searchMovies: mocks.searchMovies };
});

vi.mock("./api/socialApi", () => ({
  fetchUserFollowing: mocks.fetchUserFollowing,
}));

describe("Phase 5.3 CineMate Movie Battles", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("renders QuizLobbyPage and allows searching/selecting movies and creating a battle", async () => {
    mocks.fetchMyQuizRooms.mockResolvedValue({ items: [] });
    mocks.fetchUserFollowing.mockResolvedValue({
      items: [{ id: "u2", username: "diya", display_name: "Diya" }],
    });
    mocks.searchMovies.mockResolvedValue({
      data: {
        results: [{ id: 27205, title: "Inception", release_date: "2010-07-16", poster_path: "/inc.jpg" }],
      },
    });
    mocks.createQuizRoom.mockResolvedValue({ room: { id: "r1" } });

    render(
      <MemoryRouter initialEntries={["/battles"]}>
        <Routes>
          <Route path="/battles" element={<QuizLobbyPage />} />
          <Route path="/battles/:roomId" element={<div>Battle Room r1</div>} />
        </Routes>
      </MemoryRouter>
    );

    const searchInput = await screen.findByLabelText("Search movies for quiz");
    fireEvent.change(searchInput, { target: { value: "Inception" } });

    const movieBtn = await screen.findByRole("button", { name: /Inception/i });
    fireEvent.click(movieBtn);

    expect(screen.getByText("Selected Movies (1)")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "@diya" }));
    fireEvent.click(screen.getByRole("button", { name: "Create Battle Room" }));

    await waitFor(() => {
      expect(mocks.createQuizRoom).toHaveBeenCalledWith(
        expect.objectContaining({
          question_count: 5,
          round_duration_seconds: 25,
          difficulty: "mixed",
          invited_user_ids: ["u2"],
        })
      );
    });
  });

  it("renders active QuizRoomPage round, submits answer, and renders completed match review", async () => {
    const activeRoom = {
      id: "r1",
      room_code: "ABC123",
      host_id: "u1",
      is_host: true,
      selected_movies: [{ tmdb_id: 27205, title: "Inception" }],
      question_count: 1,
      round_duration_seconds: 30,
      status: "active",
      current_round_index: 0,
      round_ends_at: new Date(Date.now() + 25000).toISOString(),
      has_answered_current: false,
      current_question: {
        round_index: 0,
        question_id: "q1",
        difficulty: "hard",
        question_text: "What motivates Cobb's obsession with returning home?",
        options: ["His children and guilt over Mal", "A heist bet", "A racing trophy", "A political campaign"],
      },
      participants: [{ user_id: "u1", username: "aarav", score: 0, correct_count: 0 }],
      match_review: null,
    };

    mocks.fetchQuizRoom.mockResolvedValue({ room: activeRoom });
    mocks.submitQuizAnswer.mockResolvedValue({
      room: {
        ...activeRoom,
        status: "completed",
        participants: [{ user_id: "u1", username: "aarav", score: 185, correct_count: 1 }],
        match_review: [
          {
            round_index: 0,
            question_id: "q1",
            difficulty: "hard",
            question_text: activeRoom.current_question.question_text,
            options: activeRoom.current_question.options,
            correct_index: 0,
            explanation: "Cobb is driven by returning to his children and resolving his guilt.",
            my_answer: { selected_index: 0, is_correct: true, points_earned: 185 },
          },
        ],
      },
    });

    render(
      <MemoryRouter initialEntries={["/battles/r1"]}>
        <Routes>
          <Route path="/battles/:roomId" element={<QuizRoomPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText(/What motivates Cobb's obsession/i)).toBeTruthy();
    const answerBtn = screen.getByRole("button", { name: /His children and guilt over Mal/i });
    await waitFor(() => expect(answerBtn.disabled).toBe(false));
    fireEvent.click(answerBtn);

    expect(await screen.findByText(/Match Review & Explanations/i)).toBeTruthy();
    expect(screen.getAllByText(/185 pts/).length).toBeGreaterThanOrEqual(1);
  });
});
