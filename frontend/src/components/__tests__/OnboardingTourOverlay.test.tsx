import { describe, it, expect, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import OnboardingTourOverlay from "../OnboardingTourOverlay";
import { OnboardingTourProvider, useOnboardingTour } from "../../contexts/OnboardingTourContext";

function SignupPage() {
  const tour = useOnboardingTour();
  return (
    <div>
      <div data-tour="signup-form">form</div>
      <button data-tour="signup-submit">submit</button>
      <button onClick={tour.start}>start tour</button>
    </div>
  );
}

function DashboardPage() {
  return (
    <div>
      <a data-tour="nav-syllabus" href="/syllabus">
        Syllabus
      </a>
    </div>
  );
}

function renderApp() {
  return render(
    <MemoryRouter initialEntries={["/signup"]}>
      <OnboardingTourProvider>
        <Routes>
          <Route path="/signup" element={<SignupPage />} />
          <Route path="/dashboard" element={<DashboardPage />} />
        </Routes>
        <OnboardingTourOverlay />
      </OnboardingTourProvider>
    </MemoryRouter>,
  );
}

describe("OnboardingTourOverlay", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it("renders nothing when the tour is inactive", () => {
    renderApp();
    expect(screen.queryByText("Create your account")).not.toBeInTheDocument();
  });

  it("shows the tooltip for the current step once its target is found", async () => {
    renderApp();
    fireEvent.click(screen.getByText("start tour"));

    expect(await screen.findByText("Create your account")).toBeInTheDocument();
    expect(screen.getByText(/Fill in your name, email, password/)).toBeInTheDocument();
  });

  it("Next advances to the next step on the same page", async () => {
    renderApp();
    fireEvent.click(screen.getByText("start tour"));
    await screen.findByText("Create your account");

    fireEvent.click(screen.getByText("Next"));

    expect(await screen.findByText("Sign up")).toBeInTheDocument();
  });

  it("Next on the last step of a page navigates and shows the next page's step", async () => {
    renderApp();
    fireEvent.click(screen.getByText("start tour"));
    await screen.findByText("Create your account");

    fireEvent.click(screen.getByText("Next")); // -> signup-submit
    await screen.findByText("Sign up");
    fireEvent.click(screen.getByText("Next")); // -> nav-syllabus, on /dashboard

    expect(await screen.findByText("Set up your syllabus")).toBeInTheDocument();
  });

  it("the skip (X) button hides the overlay", async () => {
    renderApp();
    fireEvent.click(screen.getByText("start tour"));
    await screen.findByText("Create your account");

    fireEvent.click(screen.getByLabelText("Skip tour"));

    expect(screen.queryByText("Create your account")).not.toBeInTheDocument();
  });

  it("the Skip button next to Next also ends the tour", async () => {
    renderApp();
    fireEvent.click(screen.getByText("start tour"));
    await screen.findByText("Create your account");

    fireEvent.click(screen.getByRole("button", { name: "Skip" }));

    expect(screen.queryByText("Create your account")).not.toBeInTheDocument();
  });
});
