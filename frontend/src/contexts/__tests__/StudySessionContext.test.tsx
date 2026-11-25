import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, act, fireEvent } from "@testing-library/react";
import { StudySessionProvider, useStudySession } from "../StudySessionContext";
import StudySessionTimer from "../../components/StudySessionTimer";
import * as studySessionsApi from "../../api/studySessions";
import type { StudySession } from "../../api/studySessions";

vi.mock("../../api/studySessions");

const sampleSession: StudySession = {
  id: 1,
  started_at: "2026-09-12T00:00:00Z",
  ended_at: null,
  video_seconds: 0,
  quiz_seconds: 0,
  reading_seconds: 0,
  mentor_seconds: 0,
  paper_seconds: 0,
  idle_seconds: 0,
  status: "active",
  events: [],
};

function Harness() {
  const { start, logActivity } = useStudySession();
  return (
    <>
      <button onClick={start}>start session</button>
      <button onClick={() => logActivity({ type: "video", title: "Intro", duration_seconds: 30 })}>
        log activity
      </button>
      <StudySessionTimer />
    </>
  );
}

function renderHarness() {
  return render(
    <StudySessionProvider>
      <Harness />
    </StudySessionProvider>,
  );
}

describe("StudySessionContext + StudySessionTimer", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.mocked(studySessionsApi.startStudySession).mockResolvedValue(sampleSession);
    vi.mocked(studySessionsApi.endStudySession).mockResolvedValue({ ...sampleSession, status: "ended" });
    vi.mocked(studySessionsApi.logStudySessionEvent).mockResolvedValue(sampleSession);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("hides the timer until a session starts, then ticks elapsed time", async () => {
    renderHarness();
    expect(screen.queryByText("Study session")).not.toBeInTheDocument();

    await act(async () => {
      fireEvent.click(screen.getByText("start session"));
    });
    expect(studySessionsApi.startStudySession).toHaveBeenCalled();
    expect(screen.getByText("Study session")).toBeInTheDocument();
    expect(screen.getByText("00:00")).toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(65_000);
    });
    expect(screen.getByText("01:05")).toBeInTheDocument();
  });

  it("ends the session and hides the timer when End is clicked", async () => {
    renderHarness();
    await act(async () => {
      fireEvent.click(screen.getByText("start session"));
    });
    expect(screen.getByText("Study session")).toBeInTheDocument();

    await act(async () => {
      fireEvent.click(screen.getByLabelText("End study session"));
    });
    expect(studySessionsApi.endStudySession).toHaveBeenCalledWith(1);
    expect(screen.queryByText("Study session")).not.toBeInTheDocument();
  });

  it("ends the session when the browser exits fullscreen (e.g. Esc key)", async () => {
    renderHarness();
    await act(async () => {
      fireEvent.click(screen.getByText("start session"));
    });
    expect(screen.getByText("Study session")).toBeInTheDocument();

    await act(async () => {
      document.dispatchEvent(new Event("fullscreenchange"));
    });
    expect(studySessionsApi.endStudySession).toHaveBeenCalledWith(1);
    expect(screen.queryByText("Study session")).not.toBeInTheDocument();
  });

  it("logs an activity against the active session, and is a no-op with no active session", async () => {
    renderHarness();

    fireEvent.click(screen.getByText("log activity"));
    expect(studySessionsApi.logStudySessionEvent).not.toHaveBeenCalled();

    await act(async () => {
      fireEvent.click(screen.getByText("start session"));
    });
    fireEvent.click(screen.getByText("log activity"));
    expect(studySessionsApi.logStudySessionEvent).toHaveBeenCalledWith(1, {
      type: "video",
      title: "Intro",
      duration_seconds: 30,
    });
  });
});
