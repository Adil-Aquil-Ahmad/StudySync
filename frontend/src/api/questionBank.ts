import client from "./client";

export interface ChapterBank {
  topic_id: number;
  title: string;
  total: number;
  with_answers: number;
  from_book: number;
  from_web: number;
  from_text: number;
}

export interface BankSummary {
  total: number;
  chapters: ChapterBank[];
}

export interface BankQuestion {
  id: number;
  topic_id: number;
  source: string;
  source_url: string | null;
  section: string | null;
  text: string;
  type: string;
  options: string[] | null;
  answer: string | null;
  marks: number | null;
}

export interface ImportResult {
  topic_id: number;
  chapter: string;
  found: number;
  added: number;
  url?: string | null;
  error?: string | null;
}

export async function getQuestionBank(bookId: number): Promise<BankSummary> {
  const { data } = await client.get<BankSummary>(`/books/${bookId}/question-bank`);
  return data;
}

export async function listChapterQuestions(bookId: number, topicId: number): Promise<BankQuestion[]> {
  const { data } = await client.get<BankQuestion[]>(`/books/${bookId}/question-bank/chapters/${topicId}`);
  return data;
}

export async function importBankUrl(bookId: number, url: string, topicId?: number | null): Promise<ImportResult[]> {
  // An index page is followed chapter by chapter, which can take a while.
  const { data } = await client.post<ImportResult[]>(
    `/books/${bookId}/question-bank/url`,
    { url, topic_id: topicId ?? null },
    { timeout: 10 * 60 * 1000 },
  );
  return data;
}

export async function importBankText(bookId: number, text: string, topicId?: number | null): Promise<ImportResult[]> {
  const { data } = await client.post<ImportResult[]>(`/books/${bookId}/question-bank/text`, {
    text,
    topic_id: topicId ?? null,
  });
  return data;
}

export async function importBankFile(bookId: number, file: File, topicId?: number | null): Promise<ImportResult[]> {
  const formData = new FormData();
  formData.append("file", file);
  if (topicId) formData.append("topic_id", String(topicId));
  const { data } = await client.post<ImportResult[]>(`/books/${bookId}/question-bank/file`, formData, {
    headers: { "Content-Type": "multipart/form-data" },
    timeout: 10 * 60 * 1000,
  });
  return data;
}

export async function addBookExercises(bookId: number): Promise<BankSummary> {
  const { data } = await client.post<BankSummary>(`/books/${bookId}/question-bank/from-book`);
  return data;
}

export async function deleteBankQuestion(bookId: number, questionId: number): Promise<void> {
  await client.delete(`/books/${bookId}/question-bank/questions/${questionId}`);
}

export async function clearChapterBank(bookId: number, topicId: number): Promise<void> {
  await client.delete(`/books/${bookId}/question-bank/chapters/${topicId}`);
}

/** One line a student can read, e.g. "Added 24 questions to 3 chapters." */
export function describeImport(results: ImportResult[]): string {
  const added = results.reduce((sum, r) => sum + r.added, 0);
  const found = results.reduce((sum, r) => sum + r.found, 0);
  const chapters = results.filter((r) => r.added > 0).length;
  const failed = results.filter((r) => r.error);
  let line =
    added > 0
      ? `Added ${added} question${added === 1 ? "" : "s"} to ${chapters} chapter${chapters === 1 ? "" : "s"}.`
      : found > 0
        ? `All ${found} questions were already in the bank.`
        : "No questions found.";
  if (found > added && added > 0) line += ` ${found - added} were already there.`;
  if (failed.length) line += ` Could not open ${failed.length} page${failed.length === 1 ? "" : "s"}.`;
  return line;
}
