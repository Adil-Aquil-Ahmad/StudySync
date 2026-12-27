import client from "./client";

export type QuestionType = "mcq" | "numerical" | "short_answer";
export type QuizType = "topic_test" | "mock" | "revision" | "daily_check";

export interface QuestionPublic {
  id: number;
  text: string;
  type: QuestionType;
  options: string[] | null;
  difficulty: string;
}

export interface QuizPublic {
  id: number;
  title: string;
  type: QuizType;
  questions: QuestionPublic[];
  /** Adaptive difficulty: set from the student's last graded attempt on the topic. */
  difficulty_band?: "baseline" | "eased" | "slightly_eased" | "hold" | "raised" | null;
  target_mix?: { easy: number; medium: number; hard: number } | null;
  difficulty_reason?: string | null;
  /** The end-of-day test cannot be handed in before this time. */
  submit_opens_at?: string | null;
}

export interface QuizListItem {
  id: number;
  title: string;
  type: QuizType;
}

export interface AnswerSubmission {
  question_id: number;
  answer: string;
  time_taken_seconds?: number;
}

export interface ResponseResult {
  question_id: number;
  question_text: string;
  student_answer: string;
  is_correct: boolean | null;
  correct_answer: string | null;
  awarded_fraction: number | null;
  pending_review: boolean;
}

export interface TopicCompletionPrompt {
  topic_id: number;
  title: string;
}

export interface AttemptResult {
  attempt_id: number;
  score: number;
  max_score: number;
  results: ResponseResult[];
  eligible_for_completion: TopicCompletionPrompt[];
}

export async function listQuizzes(): Promise<QuizListItem[]> {
  const { data } = await client.get<QuizListItem[]>("/quizzes");
  return data;
}

export async function getQuiz(quizId: number): Promise<QuizPublic> {
  const { data } = await client.get<QuizPublic>(`/quizzes/${quizId}`);
  return data;
}

export async function generateQuiz(topicId: number): Promise<QuizPublic> {
  const { data } = await client.post<QuizPublic>("/quizzes/generate", { topic_id: topicId });
  return data;
}

export async function submitAttempt(quizId: number, answers: AnswerSubmission[]): Promise<AttemptResult> {
  const { data } = await client.post<AttemptResult>(`/quizzes/${quizId}/attempts`, { answers });
  return data;
}

export async function getAttempt(attemptId: number): Promise<AttemptResult> {
  const { data } = await client.get<AttemptResult>(`/quizzes/attempts/${attemptId}`);
  return data;
}

export interface AttemptSummary {
  id: number;
  quiz_id: number;
  quiz_title: string;
  score: number | null;
  completed_at: string | null;
}

export async function listMyAttempts(): Promise<AttemptSummary[]> {
  const { data } = await client.get<AttemptSummary[]>("/quizzes/attempts/me");
  return data;
}
