import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent, act } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import QuizTake from "../QuizTake";
import * as quizApi from "../../api/quiz";
import * as syllabusApi from "../../api/syllabus";
import { StudySessionProvider } from "../../contexts/StudySessionContext";

vi.mock("../../api/quiz");
vi.mock("../../api/syllabus");
vi.mock("../../api/studySessions");

function renderQuizTake() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <StudySessionProvider>
        <MemoryRouter initialEntries={["/quiz/1"]}>
          <Routes>
            <Route path="/quiz/:quizId" element={<QuizTake />} />
          </Routes>
        </MemoryRouter>
      </StudySessionProvider>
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
        {
          question_id: 1,
          question_text: "Which normal form removes partial dependency?",
          student_answer: "2NF",
          is_correct: true,
          correct_answer: "2NF",
          awarded_fraction: 1,
          pending_review: false,
        },
        {
          question_id: 2,
          question_text: "How many ACID properties?",
          student_answer: "3",
          is_correct: false,
          correct_answer: "4",
          awarded_fraction: 0,
          pending_review: false,
        },
      ],
      eligible_for_completion: [],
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
    expect(screen.getByText("Incorrect")).toBeInTheDocument();
    expect(screen.getByText(/Correct answer:/)).toBeInTheDocument();
    expect(screen.getByText("4")).toBeInTheDocument();

    expect(quizApi.submitAttempt).toHaveBeenCalledWith(1, [
      { question_id: 1, answer: "2NF" },
      { question_id: 2, answer: "3" },
    ]);
  });

  it("shows a completion popup when eligible and marks the topic completed on confirm", async () => {
    vi.mocked(quizApi.submitAttempt).mockResolvedValue({
      attempt_id: 2,
      score: 100,
      max_score: 100,
      results: [
        {
          question_id: 1,
          question_text: "Which normal form removes partial dependency?",
          student_answer: "2NF",
          is_correct: true,
          correct_answer: "2NF",
          awarded_fraction: 1,
          pending_review: false,
        },
      ],
      eligible_for_completion: [{ topic_id: 9, title: "Normalization" }],
    });
    vi.mocked(syllabusApi.updateTopicProgress).mockResolvedValue({
      id: 9,
      title: "Normalization",
      order: 1,
      description: null,
      module: null,
      status: "completed",
    });

    const user = userEvent.setup();
    renderQuizTake();

    await screen.findByText("DBMS Topic Test");
    await user.click(screen.getByLabelText("2NF"));
    await user.type(screen.getByDisplayValue(""), "4");
    await user.click(screen.getByRole("button", { name: /submit/i }));

    await waitFor(() => expect(screen.getByRole("button", { name: /mark completed/i })).toBeInTheDocument());
    expect(screen.getByText("Normalization")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /mark completed/i }));

    await waitFor(() => expect(syllabusApi.updateTopicProgress).toHaveBeenCalledWith(9, "completed"));
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: /mark completed/i })).not.toBeInTheDocument(),
    );
  });

  it("polls for updated grading and clears the pending indicator once resolved", async () => {
    vi.mocked(quizApi.submitAttempt).mockResolvedValue({
      attempt_id: 3,
      score: 50,
      max_score: 100,
      results: [
        {
          question_id: 1,
          question_text: "Which normal form removes partial dependency?",
          student_answer: "2NF",
          is_correct: true,
          correct_answer: "2NF",
          awarded_fraction: 1,
          pending_review: false,
        },
        {
          question_id: 2,
          question_text: "How many ACID properties?",
          student_answer: "4",
          is_correct: null,
          correct_answer: null,
          awarded_fraction: null,
          pending_review: true,
        },
      ],
      eligible_for_completion: [],
    });
    let resolveGetAttempt!: (value: quizApi.AttemptResult) => void;
    vi.mocked(quizApi.getAttempt).mockReturnValue(
      new Promise((resolve) => {
        resolveGetAttempt = resolve;
      }),
    );

    renderQuizTake();
    await screen.findByText("DBMS Topic Test");

    fireEvent.click(screen.getByLabelText("2NF"));
    fireEvent.change(screen.getByDisplayValue(""), { target: { value: "4" } });
    fireEvent.click(screen.getByRole("button", { name: /submit/i }));

    await waitFor(() => expect(screen.getAllByText("Grading in progress...").length).toBeGreaterThan(0));
    expect(screen.getByText("50%")).toBeInTheDocument();

    await act(async () => {
      resolveGetAttempt({
        attempt_id: 3,
        score: 75,
        max_score: 100,
        results: [
          {
            question_id: 1,
            question_text: "Which normal form removes partial dependency?",
            student_answer: "2NF",
            is_correct: true,
            correct_answer: "2NF",
            awarded_fraction: 1,
            pending_review: false,
          },
          {
            question_id: 2,
            question_text: "How many ACID properties?",
            student_answer: "4",
            is_correct: false,
            correct_answer: "4",
            awarded_fraction: 0.5,
            pending_review: false,
          },
        ],
        eligible_for_completion: [],
      });
    });

    await waitFor(() => expect(screen.getByText("75%")).toBeInTheDocument());
    expect(screen.queryByText("Grading in progress...")).not.toBeInTheDocument();
    expect(screen.getByText("Partially correct (50%)")).toBeInTheDocument();
  });
});
