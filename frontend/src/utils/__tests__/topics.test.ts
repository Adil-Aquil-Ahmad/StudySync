import { describe, expect, it } from "vitest";
import { flattenTopics, getRecommendedTopics } from "../topics";
import type { SyllabusSummary } from "../../api/syllabus";

function topic(id: number, status: "not_started" | "in_progress" | "completed") {
  return { id, title: `Topic ${id}`, order: id, description: null, module: null, status };
}

describe("flattenTopics", () => {
  it("flattens subjects into topics tagged with their subject name", () => {
    const syllabus: SyllabusSummary = {
      overall_completion_percent: 0,
      subjects: [
        { id: 1, name: "NLP", code: "NLP", topics: [topic(1, "not_started")] },
        { id: 2, name: "DBMS", code: "DBMS", topics: [topic(2, "not_started")] },
      ],
    };
    const flat = flattenTopics(syllabus);
    expect(flat).toEqual([
      { ...topic(1, "not_started"), subjectName: "NLP" },
      { ...topic(2, "not_started"), subjectName: "DBMS" },
    ]);
  });

  it("returns an empty array when syllabus is undefined", () => {
    expect(flattenTopics(undefined)).toEqual([]);
  });
});

describe("getRecommendedTopics", () => {
  it("excludes completed topics and caps at the limit", () => {
    const flat = [
      { ...topic(1, "completed"), subjectName: "NLP" },
      { ...topic(2, "not_started"), subjectName: "NLP" },
      { ...topic(3, "in_progress"), subjectName: "NLP" },
      { ...topic(4, "not_started"), subjectName: "NLP" },
      { ...topic(5, "not_started"), subjectName: "NLP" },
    ];
    const recommended = getRecommendedTopics(flat);
    expect(recommended.map((t) => t.id)).toEqual([2, 3, 4]);
  });

  it("returns fewer than the limit when not enough uncompleted topics exist", () => {
    const flat = [
      { ...topic(1, "completed"), subjectName: "NLP" },
      { ...topic(2, "not_started"), subjectName: "NLP" },
    ];
    expect(getRecommendedTopics(flat).map((t) => t.id)).toEqual([2]);
  });
});
