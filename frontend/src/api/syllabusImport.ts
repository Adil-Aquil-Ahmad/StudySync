import client from "./client";

export interface ExtractedTopic {
  title: string;
  description: string;
}

export interface ExtractedModule {
  module_name: string;
  topics: ExtractedTopic[];
}

export interface ExtractedSyllabus {
  subject_name: string;
  subject_code: string;
  modules: ExtractedModule[];
}

export interface SyllabusImportResult {
  subject_id: number;
  topics_created: number;
}

export async function previewSyllabusImport(file: File): Promise<ExtractedSyllabus> {
  const formData = new FormData();
  formData.append("file", file);
  const { data } = await client.post<ExtractedSyllabus>("/syllabus/import/preview", formData, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data;
}

export async function confirmSyllabusImport(payload: ExtractedSyllabus): Promise<SyllabusImportResult> {
  const { data } = await client.post<SyllabusImportResult>("/syllabus/import/confirm", payload);
  return data;
}
