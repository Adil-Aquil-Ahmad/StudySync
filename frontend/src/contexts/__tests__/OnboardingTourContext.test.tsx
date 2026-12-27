import { describe, it, expect, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { OnboardingTourProvider, useOnboardingTour, TOUR_STEPS } from "../OnboardingTourContext";

function Harness() {
  const tour = useOnboardingTour();
  return (
    <div>
      <p>status: {tour.status}</p>
      <p>step: {tour.currentStep?.id ?? "none"}</p>
      <button onClick={tour.start}>start</button>
      <button onClick={tour.next}>next</button>
      <button onClick={tour.back}>back</button>
      <button onClick={tour.skip}>skip</button>
    </div>
  );
}

function renderHarness(initialPath = "/signup") {
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <OnboardingTourProvider>
        <Routes>
          <Route path="*" element={<Harness />} />
        </Routes>
      </OnboardingTourProvider>
    </MemoryRouter>,
  );
}

describe("OnboardingTourContext", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it("starts inactive with no stored state", () => {
    renderHarness();
    expect(screen.getByText("status: not_started")).toBeInTheDocument();
    expect(screen.getByText("step: none")).toBeInTheDocument();
  });

  it("a signed-in replay skips the sign-up steps and cannot step back to them", () => {
    localStorage.setItem("access_token", "signed-in");
    renderHarness("/settings");
    fireEvent.click(screen.getByText("start"));
    const firstInApp = TOUR_STEPS.find((s) => s.route !== "/signup")!;
    expect(screen.getByText(`step: ${firstInApp.id}`)).toBeInTheDocument();
    fireEvent.click(screen.getByText("back"));
    expect(screen.getByText(`step: ${firstInApp.id}`)).toBeInTheDocument();
  });

  it("start() activates the tour at the first step", () => {
    renderHarness();
    fireEvent.click(screen.getByText("start"));
    expect(screen.getByText("status: active")).toBeInTheDocument();
    expect(screen.getByText(`step: ${TOUR_STEPS[0].id}`)).toBeInTheDocument();
  });

  it("next() advances through steps that share the current route", () => {
    renderHarness();
    fireEvent.click(screen.getByText("start"));
    fireEvent.click(screen.getByText("next"));
    expect(screen.getByText(`step: ${TOUR_STEPS[1].id}`)).toBeInTheDocument();
  });

  it("back() returns to the previous step", () => {
    renderHarness();
    fireEvent.click(screen.getByText("start"));
    fireEvent.click(screen.getByText("next"));
    fireEvent.click(screen.getByText("back"));
    expect(screen.getByText(`step: ${TOUR_STEPS[0].id}`)).toBeInTheDocument();
  });

  it("skip() marks the tour skipped and hides the current step", () => {
    renderHarness();
    fireEvent.click(screen.getByText("start"));
    fireEvent.click(screen.getByText("skip"));
    expect(screen.getByText("status: skipped")).toBeInTheDocument();
    expect(screen.getByText("step: none")).toBeInTheDocument();
  });

  it("advancing past the last step marks the tour completed", () => {
    renderHarness();
    fireEvent.click(screen.getByText("start"));
    for (let i = 0; i < TOUR_STEPS.length; i++) {
      fireEvent.click(screen.getByText("next"));
    }
    expect(screen.getByText("status: completed")).toBeInTheDocument();
  });

  it("persists state to localStorage and restores it on remount", () => {
    const { unmount } = renderHarness();
    fireEvent.click(screen.getByText("start"));
    fireEvent.click(screen.getByText("next"));
    unmount();

    renderHarness();
    expect(screen.getByText("status: active")).toBeInTheDocument();
    expect(screen.getByText(`step: ${TOUR_STEPS[1].id}`)).toBeInTheDocument();
  });
});
