import client from "./client";

export interface StudyLockState {
  local_date: string;
  enforced: boolean;
  required_seconds: number;
  credited_seconds: number;
  remaining_seconds: number;
  completed: boolean;
  completed_at: string | null;
  override_count: number;
  /** "study" until the minutes are earned, then "quiz" until today's check is passed. */
  phase: "study" | "quiz" | "done";
  quiz_required: boolean;
  quiz_passed: boolean;
  quiz_pass_percent: number;
  /** Every day needs time on a chapter never studied before; revision counts half. */
  new_topic_seconds?: number;
  new_topic_required_seconds?: number;
  revision_seconds?: number;
  daily_caps?: Record<string, { used: number; cap: number }>;
  /** The end-of-day test cannot be handed in sooner than this after it is set. */
  test_min_seconds?: number;
  should_lock: boolean;
}

export interface StudyGoal {
  required_minutes: number;
  timezone: string;
  enforced: boolean;
  has_unlock_code: boolean;
  require_quiz: boolean;
  quiz_pass_percent: number;
}

export async function getLockState(): Promise<StudyLockState> {
  const { data } = await client.get<StudyLockState>("/study-lock/today");
  return data;
}

export async function getStudyGoal(): Promise<StudyGoal> {
  const { data } = await client.get<StudyGoal>("/study-lock/goal");
  return data;
}

export async function setStudyGoal(payload: {
  required_minutes: number;
  timezone: string;
  enforced: boolean;
  unlock_code?: string;
  require_quiz?: boolean;
  quiz_pass_percent?: number;
  current_unlock_code?: string;
}): Promise<StudyGoal> {
  const { data } = await client.put<StudyGoal>("/study-lock/goal", payload);
  return data;
}

export async function unlockWithParentCode(unlockCode: string): Promise<{ unlocked: boolean; reason: string }> {
  const { data } = await client.post("/study-lock/unlock", { unlock_code: unlockCode });
  return data;
}

/** Log credited study time. Only called while the student is actually active. */
export async function creditStudyTime(
  sessionId: number,
  type: "video" | "quiz" | "pdf" | "book" | "mentor",
  title: string,
  durationSeconds: number,
): Promise<void> {
  await client.post(`/study-sessions/${sessionId}/events`, {
    type,
    title,
    duration_seconds: durationSeconds,
  });
}

/** Generate today's end-of-day test. Passing it releases the lock. */
export async function createDailyQuiz(): Promise<{ quiz_id: number; topics: string[] }> {
  const { data } = await client.post<{ quiz_id: number; topics: string[] }>("/study-lock/quiz");
  return data;
}
