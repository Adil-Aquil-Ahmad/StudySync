import client from "./client";

export type StudySessionEventType = "video" | "quiz";
export type StudySessionStatus = "active" | "ended";

export interface StudySessionEvent {
  id: number;
  type: StudySessionEventType;
  title: string;
  reference_id: string | null;
  score: number | null;
  duration_seconds: number;
  created_at: string;
}

export interface StudySession {
  id: number;
  started_at: string;
  ended_at: string | null;
  video_seconds: number;
  quiz_seconds: number;
  idle_seconds: number;
  status: StudySessionStatus;
  events: StudySessionEvent[];
}

export interface LogEventPayload {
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
