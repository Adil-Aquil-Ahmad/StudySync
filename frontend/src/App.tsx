import { Routes, Route } from "react-router-dom";
import ProtectedRoute from "./components/ProtectedRoute";
import GuestRoute from "./components/GuestRoute";
import AppShell from "./components/AppShell";
import OnboardingTourOverlay from "./components/OnboardingTourOverlay";
import StudyLockOverride from "./components/StudyLockOverride";
import { OnboardingTourProvider } from "./contexts/OnboardingTourContext";
import Landing from "./pages/Landing";
import Login from "./pages/Login";
import Signup from "./pages/Signup";
import Dashboard from "./pages/Dashboard";
import Syllabus from "./pages/Syllabus";
import Books from "./pages/Books";
import Quiz from "./pages/Quiz";
import QuestionPapers from "./pages/QuestionPapers";
import QuizTake from "./pages/QuizTake";
import QuizAttemptReview from "./pages/QuizAttemptReview";
import Analytics from "./pages/Analytics";
import Comparison from "./pages/Comparison";
import Mentor from "./pages/Mentor";
import Videos from "./pages/Videos";
import Goals from "./pages/Goals";
import StudySessions from "./pages/StudySessions";
import StudyMode from "./pages/StudyMode";
import Settings from "./pages/Settings";

export default function App() {
  return (
    <OnboardingTourProvider>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route element={<GuestRoute />}>
          <Route path="/login" element={<Login />} />
          <Route path="/signup" element={<Signup />} />
        </Route>
        <Route element={<ProtectedRoute />}>
          <Route element={<AppShell />}>
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/syllabus" element={<Syllabus />} />
            <Route path="/books" element={<Books />} />
            <Route path="/quiz" element={<Quiz />} />
            <Route path="/quiz/:quizId" element={<QuizTake />} />
            <Route path="/quiz/attempts/:attemptId" element={<QuizAttemptReview />} />
            <Route path="/question-papers" element={<QuestionPapers />} />
            <Route path="/analytics" element={<Analytics />} />
            <Route path="/comparison" element={<Comparison />} />
            <Route path="/mentor" element={<Mentor />} />
            <Route path="/videos" element={<Videos />} />
            <Route path="/goals" element={<Goals />} />
            <Route path="/study-sessions" element={<StudySessions />} />
            <Route path="/study-mode" element={<StudyMode />} />
            <Route path="/settings" element={<Settings />} />
          </Route>
        </Route>
      </Routes>
      <OnboardingTourOverlay />
      <StudyLockOverride />
    </OnboardingTourProvider>
  );
}
