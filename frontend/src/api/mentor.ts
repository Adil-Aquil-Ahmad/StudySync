import client from "./client";

export type MessageRole = "user" | "assistant";

export interface MentorMessage {
  id: number;
  role: MessageRole;
  content: string;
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
