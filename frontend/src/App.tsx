import { Routes, Route } from "react-router-dom";
import ProtectedRoute from "./components/ProtectedRoute";
import AppShell from "./components/AppShell";
import Landing from "./pages/Landing";
import Login from "./pages/Login";
import Signup from "./pages/Signup";
import Dashboard from "./pages/Dashboard";
import Syllabus from "./pages/Syllabus";
import Quiz from "./pages/Quiz";
import QuizTake from "./pages/QuizTake";
import Analytics from "./pages/Analytics";
import Mentor from "./pages/Mentor";
import Videos from "./pages/Videos";
import Goals from "./pages/Goals";
import Settings from "./pages/Settings";

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/login" element={<Login />} />
      <Route path="/signup" element={<Signup />} />
      <Route element={<ProtectedRoute />}>
        <Route element={<AppShell />}>
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/syllabus" element={<Syllabus />} />
          <Route path="/quiz" element={<Quiz />} />
          <Route path="/quiz/:quizId" element={<QuizTake />} />
          <Route path="/analytics" element={<Analytics />} />
          <Route path="/mentor" element={<Mentor />} />
          <Route path="/videos" element={<Videos />} />
          <Route path="/goals" element={<Goals />} />
          <Route path="/settings" element={<Settings />} />
        </Route>
      </Route>
    </Routes>
  );
}
