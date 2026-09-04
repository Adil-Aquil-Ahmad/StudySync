import client from "./client";

export type ActivityType = "quiz_completed" | "topic_completed" | "mentor_question" | "goal_updated";

export interface ActivityItem {
  type: ActivityType;
  title: string;
  timestamp: string;
}

export async function getMyActivity(): Promise<ActivityItem[]> {
  const { data } = await client.get<ActivityItem[]>("/activity/me");
  return data;
}
