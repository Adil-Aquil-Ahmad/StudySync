import client from "./client";

export interface StudyDocument {
  id: number;
  filename: string;
  mime_type: string;
  page_count: number;
  created_at: string;
}

export interface ExplainMessage {
  role: "user" | "assistant";
  content: string;
}

export interface ExplainRequest {
  page_number: number;
  selected_text: string;
  question?: string;
  conversation?: ExplainMessage[];
}

export interface ExplainResponse {
  answer: string;
  prompt_used: string;
}

export async function uploadStudyDocument(file: File): Promise<StudyDocument> {
  const formData = new FormData();
  formData.append("file", file);
  const { data } = await client.post<StudyDocument>("/study-documents", formData, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data;
}

export async function explainSelection(documentId: number, payload: ExplainRequest): Promise<ExplainResponse> {
  const { data } = await client.post<ExplainResponse>(`/study-documents/${documentId}/explain`, payload);
  return data;
}
