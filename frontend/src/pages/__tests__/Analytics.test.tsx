import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import Analytics from "../Analytics";
import * as analyticsApi from "../../api/analytics";
import * as quizApi from "../../api/quiz";

vi.mock("../../api/analytics");
vi.mock("../../api/quiz");

function renderAnalytics() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <Analytics />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Analytics", () => {
  beforeEach(() => {
    vi.mocked(quizApi.listMyAttempts).mockResolvedValue([]);
  });

  it("shows an empty state when there is no quiz history", async () => {
    vi.mocked(analyticsApi.getMyAnalytics).mockResolvedValue({
      topics: [],
      weak_topics: [],
      strong_topics: [],
      recent_papers: [],
    });

    renderAnalytics();

    expect(await screen.findByText(/No quiz attempts yet/i)).toBeInTheDocument();
  });

  it("surfaces weak topics in a dedicated callout with a warning marker", async () => {
    vi.mocked(analyticsApi.getMyAnalytics).mockResolvedValue({
      topics: [
        {
          topic_id: 1,
          topic_title: "Deadlocks",
          subject_name: "Operating Systems",
          answered_count: 5,
          correct_count: 1,
          accuracy_percent: 20,
          classification: "weak",
        },
        {
          topic_id: 2,
          topic_title: "Normalization",
          subject_name: "DBMS",
          answered_count: 5,
          correct_count: 5,
          accuracy_percent: 100,
          classification: "strong",
        },
      ],
      weak_topics: [
        {
          topic_id: 1,
          topic_title: "Deadlocks",
          subject_name: "Operating Systems",
          answered_count: 5,
          correct_count: 1,
          accuracy_percent: 20,
          classification: "weak",
        },
      ],
      strong_topics: [],
      recent_papers: [],
    });

    renderAnalytics();

    expect(await screen.findByText("Needs attention")).toBeInTheDocument();
    const deadlocksEntries = await screen.findAllByText("Deadlocks");
    expect(deadlocksEntries.length).toBeGreaterThanOrEqual(1);
    const warnings = await screen.findAllByText(/20%/);
    expect(warnings.some((el) => el.textContent?.includes("⚠️"))).toBe(true);
  });
});
