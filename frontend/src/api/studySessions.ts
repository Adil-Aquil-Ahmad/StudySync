import client from "./client";

export type StudySessionEventType = "video" | "quiz" | "pdf" | "book" | "mentor" | "paper";
export type StudySessionStatus = "active" | "ended";

export interface StudySessionEvent {
  id: number;
  type: StudySessionEventType;
  title: string;
  reference_id: string | null;
  score: number | null;
  duration_seconds: number;
  /** Which chapter the time was spent on, resolved for display. */
  topic_id: number | null;
  topic_title: string | null;
  subject_name: string | null;
  paper_id: number | null;
  paper_title: string | null;
  paper_type: string | null;
  /** null for non-paper work; false means this time earns no credit yet. */
  has_answer_copy: boolean | null;
  created_at: string;
}

export interface StudySession {
  id: number;
  started_at: string;
  ended_at: string | null;
  video_seconds: number;
  quiz_seconds: number;
  reading_seconds: number;
  mentor_seconds: number;
  paper_seconds: number;
  idle_seconds: number;
  status: StudySessionStatus;
  events: StudySessionEvent[];
}

export interface LogEventPayload {
  /** Which chapter this time was spent on, when the activity has one. */
  topic_id?: number | null;
  /** The question paper being solved, for 'paper' events. */
  paper_id?: number | null;
  type: StudySessionEventType;
  title: string;
  reference_id?: string;
  score?: number;
  duration_seconds: number;
}

export async function startStudySession(): Promise<StudySession> {
  const { data } = await client.post<StudySession>("/study-sessions");
  return data;
}

export async function logStudySessionEvent(sessionId: number, payload: LogEventPayload): Promise<StudySession> {
  const { data } = await client.post<StudySession>(`/study-sessions/${sessionId}/events`, payload);
  return data;
}

export async function endStudySession(sessionId: number): Promise<StudySession> {
  const { data } = await client.post<StudySession>(`/study-sessions/${sessionId}/end`);
  return data;
}

export async function listMyStudySessions(): Promise<StudySession[]> {
  const { data } = await client.get<StudySession[]>("/study-sessions/me");
  return data;
}
