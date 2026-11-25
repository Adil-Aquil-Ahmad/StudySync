import client from "./client";

export type PaperType =
  | "midterm"
  | "endterm"
  | "unit_test"
  | "half_yearly"
  | "annual"
  | "practice";

export interface MarkingSchemeEntry {
  marks: number;
  count: number;
}

export interface QuestionPaperBlueprint {
  total_marks: number;
  scheme: MarkingSchemeEntry[];
  duration_minutes?: number | null;
  topic_ids?: number[] | null;
  instructions?: string | null;
}
export type PaperSource = "past" | "generated";

export interface ParsedPaperQuestion {
  number: string;
  text: string;
  marks: number | null;
  section: string | null;
  /** Answering this needs a drawing, so a photo of the work is expected. */
  expects_diagram?: boolean;
}

export interface ParsedQuestionPaper {
  title: string;
  total_marks: number | null;
  questions: ParsedPaperQuestion[];
}

export interface QuestionPaperSummary {
  id: number;
  subject_id: number;
  paper_type: PaperType;
  source: PaperSource;
  title: string;
  total_marks: number | null;
  /** Null when the paper never recorded one; the PDF then prints a suggested duration. */
  duration_minutes: number | null;
  created_at: string;
}

export interface QuestionPaperQuestion extends ParsedPaperQuestion {
  id: number;
}

export interface QuestionPaperDetail extends QuestionPaperSummary {
  questions: QuestionPaperQuestion[];
}

export async function parseQuestionPaper(
  file: File,
  subjectId: number,
  paperType: PaperType,
): Promise<ParsedQuestionPaper> {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("subject_id", String(subjectId));
  formData.append("paper_type", paperType);
  const { data } = await client.post<ParsedQuestionPaper>("/question-papers/parse", formData, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data;
}

export async function confirmQuestionPaper(
  subjectId: number,
  paperType: PaperType,
  parsed: ParsedQuestionPaper,
): Promise<QuestionPaperDetail> {
  const { data } = await client.post<QuestionPaperDetail>("/question-papers/confirm", {
    subject_id: subjectId,
    paper_type: paperType,
    title: parsed.title,
    total_marks: parsed.total_marks,
    questions: parsed.questions,
  });
  return data;
}

export async function listQuestionPapers(subjectId: number, paperType?: PaperType): Promise<QuestionPaperSummary[]> {
  const { data } = await client.get<QuestionPaperSummary[]>("/question-papers", {
    params: { subject_id: subjectId, paper_type: paperType },
  });
  return data;
}

export async function getQuestionPaper(paperId: number): Promise<QuestionPaperDetail> {
  const { data } = await client.get<QuestionPaperDetail>(`/question-papers/${paperId}`);
  return data;
}

/** Without a blueprint the paper is modelled on uploaded past papers. With one, it is
 *  built to that marking scheme and no past papers are needed. */
/** Download the paper as a PDF.
 *
 *  Fetched through the client rather than a plain link, because the endpoint needs the
 *  auth header and an <a href> cannot send one.
 */
export async function downloadQuestionPaperPdf(paperId: number, title: string): Promise<void> {
  const response = await client.get(`/question-papers/${paperId}/pdf`, {
    responseType: "blob",
  });

  const url = URL.createObjectURL(response.data as Blob);
  try {
    const link = document.createElement("a");
    link.href = url;
    link.download = `${title.replace(/[^A-Za-z0-9]+/g, "-").replace(/^-|-$/g, "") || "question-paper"}.pdf`;
    document.body.appendChild(link);
    link.click();
    link.remove();
  } finally {
    // Release the blob even if the click throws, so the page does not leak it.
    URL.revokeObjectURL(url);
  }
}

export async function generateQuestionPaper(
  subjectId: number,
  paperType: PaperType,
  blueprint?: QuestionPaperBlueprint,
  topicIds?: number[],
): Promise<QuestionPaperDetail> {
  const { data } = await client.post<QuestionPaperDetail>("/question-papers/generate", {
    subject_id: subjectId,
    paper_type: paperType,
    // Omitted entirely when nothing is selected, which means "the whole subject".
    ...(topicIds && topicIds.length > 0 ? { topic_ids: topicIds } : {}),
    ...(blueprint ? { blueprint } : {}),
  });
  return data;
}

export interface SubmissionImage {
  id: number;
  original_filename: string | null;
  content_type: string;
  page_order: number;
}

export interface QuestionMark {
  question_id: number;
  awarded_marks: number;
  max_marks: number;
  comment: string | null;
}

export interface PaperSubmission {
  id: number;
  paper_id: number;
  created_at: string;
  score_percent: number | null;
  awarded_marks: number | null;
  total_marks: number | null;
  marked_by: "ai" | "manual" | null;
  marked_at: string | null;
  feedback: string | null;
  images: SubmissionImage[];
  marks: QuestionMark[];
}

/** Uploads photos of a solved paper. Nothing grades these yet - they are stored so
 *  the work is not lost before an evaluation step exists. */
export async function submitAnswerSheets(paperId: number, files: File[]): Promise<PaperSubmission> {
  const formData = new FormData();
  for (const file of files) formData.append("files", file);
  const { data } = await client.post<PaperSubmission>(
    `/question-papers/${paperId}/submissions`,
    formData,
    { headers: { "Content-Type": "multipart/form-data" } },
  );
  return data;
}

export async function listSubmissions(paperId: number): Promise<PaperSubmission[]> {
  const { data } = await client.get<PaperSubmission[]>(`/question-papers/${paperId}/submissions`);
  return data;
}

/** API path for a submitted page. Fetch it through the client - the endpoint is
 *  authenticated, so a bare <img src> would get a 401. */
export function submissionImagePath(imageId: number): string {
  return `/question-papers/submissions/images/${imageId}`;
}

export async function deleteSubmission(submissionId: number): Promise<void> {
  await client.delete(`/question-papers/submissions/${submissionId}`);
}

/** Reads the photographed answers and marks them. Slow: one model call per page. */
export async function markSubmissionWithAi(submissionId: number): Promise<PaperSubmission> {
  const { data } = await client.post<PaperSubmission>(
    `/question-papers/submissions/${submissionId}/mark-ai`,
  );
  return data;
}

export async function markSubmissionManually(
  submissionId: number,
  unlockCode: string,
  marks: { number: string; awarded_marks: number; comment?: string }[],
  feedback?: string,
): Promise<PaperSubmission> {
  const { data } = await client.post<PaperSubmission>(
    `/question-papers/submissions/${submissionId}/mark-manual`,
    { unlock_code: unlockCode, marks, feedback },
  );
  return data;
}
