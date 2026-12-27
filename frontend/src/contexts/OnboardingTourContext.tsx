import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { isAuthenticated } from "../hooks/useAuth";

export interface TourStep {
  id: string;
  route: string;
  target: string;
  title: string;
  body: string;
  placement: "top" | "bottom" | "left" | "right";
}

export const TOUR_STEPS: TourStep[] = [
  {
    id: "signup-form",
    route: "/signup",
    target: "signup-form",
    title: "Create your account",
    body: "Fill in your name, email, password, and course details.",
    placement: "right",
  },
  {
    id: "signup-submit",
    route: "/signup",
    target: "signup-submit",
    title: "Sign up",
    body: "Click here to create your account and get started.",
    placement: "top",
  },
  {
    id: "nav-syllabus",
    route: "/dashboard",
    target: "nav-syllabus",
    title: "Set up your syllabus",
    body: "Start here — import your syllabus so StudySync knows what you're studying.",
    placement: "right",
  },
  {
    id: "nav-quiz",
    route: "/dashboard",
    target: "nav-quiz",
    title: "Practice with quizzes",
    body: "Generate AI quizzes for any topic once your syllabus is in.",
    placement: "right",
  },
  {
    id: "nav-videos",
    route: "/dashboard",
    target: "nav-videos",
    title: "Find study videos",
    body: "Search YouTube — we only show videos relevant to your syllabus.",
    placement: "right",
  },
  {
    id: "nav-mentor",
    route: "/dashboard",
    target: "nav-mentor",
    title: "Ask your AI mentor",
    body: "Get help anytime — your mentor knows your syllabus and progress.",
    placement: "right",
  },
  {
    id: "nav-goals",
    route: "/dashboard",
    target: "nav-goals",
    title: "Set goals",
    body: "Link goals to specific topics and track them over time.",
    placement: "right",
  },
  {
    id: "start-study-session",
    route: "/dashboard",
    target: "start-study-session",
    title: "Start a study session",
    body: "Track focused study time with this button — it goes fullscreen and times you.",
    placement: "bottom",
  },
  {
    id: "import-syllabus",
    route: "/syllabus",
    target: "import-syllabus",
    title: "Import your syllabus",
    body: "Click here to upload a PDF or image — we'll extract your topics automatically. You're all set!",
    placement: "bottom",
  },
];

/** Pages only a signed-out visitor sees. */
const GUEST_ROUTES = new Set(["/", "/login", "/signup"]);

type TourStatus = "not_started" | "active" | "completed" | "skipped";

interface StoredState {
  status: TourStatus;
  stepIndex: number;
}

const STORAGE_KEY = "mentorai_tour_state";

function loadState(): StoredState {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) return JSON.parse(raw) as StoredState;
  } catch {
    // ignore malformed/unavailable storage
  }
  return { status: "not_started", stepIndex: 0 };
}

function saveState(state: StoredState) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch {
    // ignore storage failures (private browsing, quota, etc.)
  }
}

interface OnboardingTourContextValue {
  status: TourStatus;
  isActive: boolean;
  currentStep: TourStep | null;
  isFirstStep: boolean;
  isLastStep: boolean;
  start: () => void;
  next: () => void;
  back: () => void;
  skip: () => void;
}

const OnboardingTourContext = createContext<OnboardingTourContextValue | null>(null);

export function OnboardingTourProvider({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const location = useLocation();
  const [state, setState] = useState<StoredState>(() => loadState());

  useEffect(() => {
    saveState(state);
  }, [state]);

  function goToIndex(index: number, direction: 1 | -1 = 1) {
    // Signed in, the sign-up steps are skipped: the tour must not walk a student out
    // to the sign-up page, where another account could be used without logging out.
    if (isAuthenticated()) {
      while (index >= 0 && index < TOUR_STEPS.length && GUEST_ROUTES.has(TOUR_STEPS[index].route)) {
        index += direction;
      }
    }
    if (index < 0) return;
    if (index >= TOUR_STEPS.length) {
      setState({ status: "completed", stepIndex: 0 });
      return;
    }
    const step = TOUR_STEPS[index];
    setState({ status: "active", stepIndex: index });
    if (step.route !== location.pathname) {
      navigate(step.route);
    }
  }

  const isActive = state.status === "active";
  const currentStep = isActive ? (TOUR_STEPS[state.stepIndex] ?? null) : null;

  const value: OnboardingTourContextValue = {
    status: state.status,
    isActive,
    currentStep,
    isFirstStep:
      state.stepIndex === 0 ||
      (isAuthenticated() && TOUR_STEPS.slice(0, state.stepIndex).every((s) => GUEST_ROUTES.has(s.route))),
    isLastStep: state.stepIndex === TOUR_STEPS.length - 1,
    start: () => goToIndex(0),
    next: () => goToIndex(state.stepIndex + 1),
    back: () => goToIndex(state.stepIndex - 1, -1),
    skip: () => setState({ status: "skipped", stepIndex: 0 }),
  };

  return <OnboardingTourContext.Provider value={value}>{children}</OnboardingTourContext.Provider>;
}

export function useOnboardingTour(): OnboardingTourContextValue {
  const ctx = useContext(OnboardingTourContext);
  if (!ctx) throw new Error("useOnboardingTour must be used within an OnboardingTourProvider");
  return ctx;
}
