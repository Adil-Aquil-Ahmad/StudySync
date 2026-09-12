import client from "./client";

export type TopicStatus = "not_started" | "in_progress" | "completed";
export type GoalStatus = "active" | "completed";

export interface Topic {
  id: number;
  title: string;
  order: number;
  description: string | null;
  module: string | null;
  status: TopicStatus;
}

export interface Subject {
  id: number;
  name: string;
  code: string;
  topics: Topic[];
}

export interface SyllabusSummary {
  subjects: Subject[];
  overall_completion_percent: number;
}

export interface GoalTopic {
  id: number;
  title: string;
}

export interface Goal {
  id: number;
  description: string;
  target_date: string;
  status: GoalStatus;
  topics: GoalTopic[];
}

export async function getMySyllabus(): Promise<SyllabusSummary> {
  const { data } = await client.get<SyllabusSummary>("/syllabus/me");
  return data;
}

export async function updateTopicProgress(topicId: number, status: TopicStatus): Promise<Topic> {
  const { data } = await client.patch<Topic>(`/syllabus/topics/${topicId}/progress`, { status });
  return data;
}

export async function listMyGoals(): Promise<Goal[]> {
  const { data } = await client.get<Goal[]>("/goals/me");
  return data;
}

export async function createGoal(description: string, target_date: string, topicIds: number[] = []): Promise<Goal> {
  const { data } = await client.post<Goal>("/goals", { description, target_date, topic_ids: topicIds });
  return data;
}
