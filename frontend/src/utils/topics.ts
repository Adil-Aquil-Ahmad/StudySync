import type { SyllabusSummary, Topic } from "../api/syllabus";

export interface FlatTopic extends Topic {
  subjectName: string;
}

export function flattenTopics(syllabus: SyllabusSummary | undefined): FlatTopic[] {
  return syllabus?.subjects.flatMap((s) => s.topics.map((t) => ({ ...t, subjectName: s.name }))) ?? [];
}

export function getRecommendedTopics(topics: FlatTopic[], limit = 3): FlatTopic[] {
  return topics.filter((t) => t.status !== "completed").slice(0, limit);
}
