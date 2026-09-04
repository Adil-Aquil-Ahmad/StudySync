import { useState, type ChangeEvent } from "react";
import { useNavigate, Link } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { signup } from "../api/auth";
import { storeTokens } from "../hooks/useAuth";

export default function Signup() {
  const navigate = useNavigate();
  const [form, setForm] = useState({
    name: "",
    email: "",
    password: "",
    course: "",
    year: 1,
    semester: 1,
    academic_year: "",
  });

  const mutation = useMutation({
    mutationFn: signup,
    onSuccess: (tokens) => {
      storeTokens(tokens);
      navigate("/dashboard");
    },
  });

  const update = (key: keyof typeof form) => (e: ChangeEvent<HTMLInputElement>) => {
    const value = key === "year" || key === "semester" ? Number(e.target.value) : e.target.value;
    setForm((prev) => ({ ...prev, [key]: value }));
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-50">
      <form
        className="w-full max-w-sm space-y-3 rounded-lg bg-white p-8 shadow"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate(form);
        }}
      >
        <h1 className="text-xl font-semibold">Create account</h1>
        <input
          className="w-full rounded border px-3 py-2"
          placeholder="Name"
          value={form.name}
          onChange={update("name")}
          required
        />
        <input
          className="w-full rounded border px-3 py-2"
          type="email"
          placeholder="Email"
          value={form.email}
          onChange={update("email")}
          required
        />
        <input
          className="w-full rounded border px-3 py-2"
          type="password"
          placeholder="Password (min 8 chars)"
          value={form.password}
          onChange={update("password")}
          minLength={8}
          required
        />
        <input
          className="w-full rounded border px-3 py-2"
          placeholder="Course (e.g. B.Tech CSE)"
          value={form.course}
          onChange={update("course")}
          required
        />
        <div className="flex gap-2">
          <input
            className="w-1/2 rounded border px-3 py-2"
            type="number"
            min={1}
            placeholder="Year"
            value={form.year}
            onChange={update("year")}
            required
          />
          <input
            className="w-1/2 rounded border px-3 py-2"
            type="number"
            min={1}
            placeholder="Semester"
            value={form.semester}
            onChange={update("semester")}
            required
          />
        </div>
        <input
          className="w-full rounded border px-3 py-2"
          placeholder="Academic Year (e.g. 2026-27)"
          value={form.academic_year}
          onChange={update("academic_year")}
          required
        />
        {mutation.isError && <p className="text-sm text-red-600">Signup failed. Try a different email.</p>}
        <button
          className="w-full rounded bg-slate-900 py-2 text-white disabled:opacity-50"
          type="submit"
          disabled={mutation.isPending}
        >
          {mutation.isPending ? "Creating..." : "Sign up"}
        </button>
        <p className="text-sm text-slate-600">
          Already have an account?{" "}
          <Link className="underline" to="/login">
            Log in
          </Link>
        </p>
      </form>
    </div>
  );
}
