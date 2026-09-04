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
}

export interface AnalyticsSummary {
  topics: TopicAnalytics[];
  weak_topics: TopicAnalytics[];
  strong_topics: TopicAnalytics[];
}

export async function getMyAnalytics(): Promise<AnalyticsSummary> {
  const { data } = await client.get<AnalyticsSummary>("/analytics/me");
  return data;
}
