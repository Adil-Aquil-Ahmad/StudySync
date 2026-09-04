import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import QuizTake from "../QuizTake";
import * as quizApi from "../../api/quiz";

vi.mock("../../api/quiz");

function renderQuizTake() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/quiz/1"]}>
        <Routes>
          <Route path="/quiz/:quizId" element={<QuizTake />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const sampleQuiz = {
  id: 1,
  title: "DBMS Topic Test",
  type: "topic_test" as const,
  questions: [
    {
      id: 1,
      text: "Which normal form removes partial dependency?",
      type: "mcq" as const,
      options: ["1NF", "2NF", "3NF"],
      difficulty: "medium",
    },
    {
      id: 2,
      text: "How many ACID properties?",
      type: "numerical" as const,
      options: null,
      difficulty: "easy",
    },
  ],
};

describe("QuizTake", () => {
  beforeEach(() => {
    vi.mocked(quizApi.getQuiz).mockResolvedValue(sampleQuiz);
  });

  it("renders quiz questions and never shows the correct answer before submission", async () => {
    renderQuizTake();

    expect(await screen.findByText("DBMS Topic Test")).toBeInTheDocument();
    expect(screen.getByText("Which normal form removes partial dependency?")).toBeInTheDocument();
    expect(screen.getByText("2NF")).toBeInTheDocument();
    expect(screen.queryByText(/correct_answer/i)).not.toBeInTheDocument();
  });

  it("submits selected answers and displays the results screen", async () => {
    vi.mocked(quizApi.submitAttempt).mockResolvedValue({
      attempt_id: 1,
      score: 50,
      max_score: 100,
      results: [
        { question_id: 1, is_correct: true, correct_answer: "2NF" },
        { question_id: 2, is_correct: false, correct_answer: "4" },
      ],
    });

    const user = userEvent.setup();
    renderQuizTake();

    await screen.findByText("DBMS Topic Test");

    await user.click(screen.getByLabelText("2NF"));
    await user.type(screen.getByDisplayValue(""), "3");
    await user.click(screen.getByRole("button", { name: /submit/i }));

    await waitFor(() => expect(screen.getByText("Results")).toBeInTheDocument());
    expect(screen.getByText("50%")).toBeInTheDocument();
    expect(screen.getByText("Correct")).toBeInTheDocument();
    expect(screen.getByText(/Incorrect \(correct answer: 4\)/)).toBeInTheDocument();

    expect(quizApi.submitAttempt).toHaveBeenCalledWith(1, [
      { question_id: 1, answer: "2NF" },
      { question_id: 2, answer: "3" },
    ]);
  });
});
