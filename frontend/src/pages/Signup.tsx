import { useEffect, useState, type ChangeEvent } from "react";
import { useNavigate, Link } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { GraduationCap } from "lucide-react";
import { signup } from "../api/auth";
import { storeTokens } from "../hooks/useAuth";
import { useOnboardingTour } from "../contexts/OnboardingTourContext";

export default function Signup() {
  const navigate = useNavigate();
  const tour = useOnboardingTour();
  const [form, setForm] = useState({
    name: "",
    email: "",
    password: "",
    course: "",
    year: 1,
    semester: 1,
    academic_year: "",
  });

  useEffect(() => {
    if (tour.status === "not_started") tour.start();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const mutation = useMutation({
    mutationFn: signup,
    onSuccess: (tokens) => {
      storeTokens(tokens);
      if (tour.isActive) tour.next();
      navigate("/dashboard");
    },
  });

  const update = (key: keyof typeof form) => (e: ChangeEvent<HTMLInputElement>) => {
    const value = key === "year" || key === "semester" ? Number(e.target.value) : e.target.value;
    setForm((prev) => ({ ...prev, [key]: value }));
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-b from-indigo-50/40 via-white to-white py-8">
      <form
        data-tour="signup-form"
        className="w-full max-w-sm space-y-3 rounded-2xl border border-slate-100 bg-white p-8 shadow-xl"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate(form);
        }}
      >
        <div className="mb-2 flex items-center justify-center gap-2">
          <GraduationCap className="h-7 w-7 text-indigo-600" />
          <span className="text-lg font-bold text-slate-900">
            Mentor<span className="text-indigo-600">AI</span>
          </span>
        </div>
        <h1 className="text-center text-xl font-semibold text-slate-900">Create account</h1>
        <input
          id="signup-name"
          name="name"
          autoComplete="name"
          className="w-full rounded-lg border border-slate-200 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-indigo-200"
          placeholder="Name"
          value={form.name}
          onChange={update("name")}
          required
        />
        <input
          id="signup-email"
          name="email"
          autoComplete="email"
          className="w-full rounded-lg border border-slate-200 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-indigo-200"
          type="email"
          placeholder="Email"
          value={form.email}
          onChange={update("email")}
          required
        />
        <input
          id="signup-password"
          name="password"
          autoComplete="new-password"
          className="w-full rounded-lg border border-slate-200 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-indigo-200"
          type="password"
          placeholder="Password (min 8 chars)"
          value={form.password}
          onChange={update("password")}
          minLength={8}
          required
        />
        <input
          id="signup-course"
          name="course"
          className="w-full rounded-lg border border-slate-200 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-indigo-200"
          placeholder="Course (e.g. B.Tech CSE)"
          value={form.course}
          onChange={update("course")}
          required
        />
        <div className="flex gap-2">
          <div className="w-1/2">
            <label htmlFor="signup-year" className="mb-1 block text-xs font-medium text-slate-500">
              Year of study
            </label>
            <input
              id="signup-year"
              name="year"
              className="w-full rounded-lg border border-slate-200 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-indigo-200"
              type="number"
              min={1}
              placeholder="e.g. 2"
              value={form.year}
              onChange={update("year")}
              required
            />
          </div>
          <div className="w-1/2">
            <label htmlFor="signup-semester" className="mb-1 block text-xs font-medium text-slate-500">
              Current semester
            </label>
            <input
              id="signup-semester"
              name="semester"
              className="w-full rounded-lg border border-slate-200 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-indigo-200"
              type="number"
              min={1}
              placeholder="e.g. 4"
              value={form.semester}
              onChange={update("semester")}
              required
            />
          </div>
        </div>
        <input
          id="signup-academic-year"
          name="academic_year"
          className="w-full rounded-lg border border-slate-200 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-indigo-200"
          placeholder="Academic Year (e.g. 2026-27)"
          value={form.academic_year}
          onChange={update("academic_year")}
          required
        />
        {mutation.isError && <p className="text-sm text-red-600">Signup failed. Try a different email.</p>}
        <button
          data-tour="signup-submit"
          className="w-full rounded-lg bg-indigo-600 py-2 font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          type="submit"
          disabled={mutation.isPending}
        >
          {mutation.isPending ? "Creating..." : "Sign up"}
        </button>
        <p className="text-center text-sm text-slate-600">
          Already have an account?{" "}
          <Link className="font-medium text-indigo-600 hover:underline" to="/login">
            Log in
          </Link>
        </p>
      </form>
    </div>
  );
}
