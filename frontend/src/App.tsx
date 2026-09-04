import { Routes, Route, Navigate } from "react-router-dom";
import ProtectedRoute from "./components/ProtectedRoute";
import Login from "./pages/Login";
import Signup from "./pages/Signup";
import Dashboard from "./pages/Dashboard";
import Syllabus from "./pages/Syllabus";
import Quiz from "./pages/Quiz";
import QuizTake from "./pages/QuizTake";
import Analytics from "./pages/Analytics";
import Mentor from "./pages/Mentor";

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/dashboard" replace />} />
      <Route path="/login" element={<Login />} />
      <Route path="/signup" element={<Signup />} />
      <Route element={<ProtectedRoute />}>
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/syllabus" element={<Syllabus />} />
        <Route path="/quiz" element={<Quiz />} />
        <Route path="/quiz/:quizId" element={<QuizTake />} />
        <Route path="/analytics" element={<Analytics />} />
        <Route path="/mentor" element={<Mentor />} />
      </Route>
    </Routes>
  );
}
