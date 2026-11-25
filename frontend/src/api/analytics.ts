import client from "./client";

export type TopicClassification = "weak" | "strong" | "insufficient_data";

export interface TopicAnalytics {
  topic_id: number;
  topic_title: string;
  subject_name: string;
  answered_count: number;
  correct_count: number;
  accuracy_percent: number;
  classification: TopicClassification;
  /** Set when a marked question paper is what flagged this chapter as weak. */
  weak_from_paper?: string | null;
}

export interface RecentPaperScore {
  submission_id: number;
  paper_id: number;
  paper_title: string;
  paper_type: string;
  score_percent: number;
  awarded_marks: number | null;
  total_marks: number | null;
  marked_by: "ai" | "manual" | null;
  marked_at: string | null;
}

export interface AnalyticsSummary {
  topics: TopicAnalytics[];
  weak_topics: TopicAnalytics[];
  strong_topics: TopicAnalytics[];
  recent_papers: RecentPaperScore[];
}

export async function getMyAnalytics(): Promise<AnalyticsSummary> {
  const { data } = await client.get<AnalyticsSummary>("/analytics/me");
  return data;
}
