import client from "./client";

export type MessageRole = "user" | "assistant";

/** A passage of the student's own material that an answer was grounded in. */
export interface MentorSource {
  label: string;
  source_type: "chapter" | "study_document" | "past_paper" | string;
  source_id: number;
  title: string;
  page: number | null;
  snippet: string;
}

export interface MentorMessage {
  id: number;
  role: MessageRole;
  content: string;
  sources?: MentorSource[] | null;
  created_at: string;
}

export interface MentorChatResponse {
  conversation_id: number;
  messages: MentorMessage[];
}

export async function getMyConversation(): Promise<MentorChatResponse> {
  const { data } = await client.get<MentorChatResponse>("/mentor/messages/me");
  return data;
}

export async function sendMentorMessage(content: string): Promise<MentorChatResponse> {
  const { data } = await client.post<MentorChatResponse>("/mentor/messages", { content });
  return data;
}
