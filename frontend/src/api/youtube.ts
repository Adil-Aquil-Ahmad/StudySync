import client from "./client";

export type VideoClassification = "relevant" | "possibly_relevant" | "irrelevant";

export interface VideoCheckResult {
  video_id: string;
  title: string;
  channel_title: string;
  classification: VideoClassification;
  reasoning: string;
}

export interface VideoCheckHistoryItem {
  id: number;
  video_id: string;
  title: string;
  classification: VideoClassification;
  reasoning: string;
  created_at: string;
}

export async function checkVideo(url: string, topicId?: number): Promise<VideoCheckResult> {
  const { data } = await client.post<VideoCheckResult>("/youtube/check", {
    url,
    topic_id: topicId ?? null,
  });
  return data;
}

export async function listMyVideoChecks(): Promise<VideoCheckHistoryItem[]> {
  const { data } = await client.get<VideoCheckHistoryItem[]>("/youtube/checks/me");
  return data;
}
