import client from "./client";

export const MIN_GRADE = 6;
export const MAX_GRADE = 12;
export const GRADES = Array.from({ length: MAX_GRADE - MIN_GRADE + 1 }, (_, i) => MIN_GRADE + i);

export interface ExtractedChapter {
  number: string;
  title: string;
  summary: string | null;
  content?: string | null;
}

export interface ExtractedBook {
  book_title: string;
  subject_code: string;
  grade: number | null;
  chapters: ExtractedChapter[];
}

export interface ChapterPublic {
  id: number;
  number: string | null;
  title: string;
  order: number;
  summary: string | null;
  has_content: boolean;
  content_chars: number;
  /** 0-based page range inside the book PDF */
  start_page: number | null;
  end_page: number | null;
}

export interface ChapterDetail extends ChapterPublic {
  content: string | null;
}

export interface BookSummary {
  id: number;
  name: string;
  code: string;
  grade: number | null;
  chapter_count: number;
  created_at: string;
  has_file: boolean;
  page_count: number | null;
}

export interface BookDetail extends BookSummary {
  chapters: ChapterPublic[];
}

export interface BookImportResult {
  book_id: number;
  chapters_created: number;
}

export async function previewBook(file: File): Promise<ExtractedBook> {
  const formData = new FormData();
  formData.append("file", file);
  const { data } = await client.post<ExtractedBook>("/books/preview", formData, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data;
}

export async function confirmBook(payload: {
  book_title: string;
  subject_code: string;
  grade: number;
  chapters: ExtractedChapter[];
}): Promise<BookImportResult> {
  const { data } = await client.post<BookImportResult>("/books/confirm", payload);
  return data;
}

/** Extracts full chapter text from the book PDF. One model call per chapter, so
 *  this is slow for a whole book - pass chapterIds to do a few at a time. */
export async function extractChapterContent(
  bookId: number,
  file: File,
  chapterIds?: number[],
): Promise<BookDetail> {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("chapter_ids", (chapterIds ?? []).join(","));
  const { data } = await client.post<BookDetail>(`/books/${bookId}/extract-content`, formData, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data;
}

export async function listBooks(): Promise<BookSummary[]> {
  const { data } = await client.get<BookSummary[]>("/books");
  return data;
}

export async function getBook(bookId: number): Promise<BookDetail> {
  const { data } = await client.get<BookDetail>(`/books/${bookId}`);
  return data;
}

export async function getChapter(chapterId: number): Promise<ChapterDetail> {
  const { data } = await client.get<ChapterDetail>(`/books/chapters/${chapterId}`);
  return data;
}

/**
 * Fetches the stored book PDF as bytes.
 *
 * Deliberately uses fetch rather than the shared axios client: this is a 40MB binary,
 * and axios' interceptors and response transforms sit between us and the bytes. Going
 * direct removes any chance of the body arriving as a string, which pdf.js would
 * reject with a confusing parse error rather than an obvious one.
 */
export async function fetchBookFile(bookId: number): Promise<ArrayBuffer> {
  const baseURL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";
  const token = localStorage.getItem("access_token");

  const response = await fetch(`${baseURL}/books/${bookId}/file`, {
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
  });

  if (!response.ok) {
    const error = new Error(`Book file request failed with HTTP ${response.status}`);
    // Shaped like an axios error so callers can keep reading err.response.status.
    (error as { response?: { status: number } }).response = { status: response.status };
    throw error;
  }

  const bytes = await response.arrayBuffer();
  if (bytes.byteLength === 0) {
    throw new Error("The book file came back empty.");
  }

  // A PDF must start with "%PDF". Catching it here names the problem precisely
  // instead of letting pdf.js fail deep inside its parser.
  const header = new TextDecoder().decode(new Uint8Array(bytes, 0, 5));
  if (!header.startsWith("%PDF")) {
    throw new Error(
      `Expected a PDF but got ${bytes.byteLength} bytes starting with ${JSON.stringify(header)}.`,
    );
  }

  return bytes;
}

/** Permanently removes a book, its chapters, and anything built from them. */
export async function deleteBook(bookId: number): Promise<void> {
  await client.delete(`/books/${bookId}`);
}
