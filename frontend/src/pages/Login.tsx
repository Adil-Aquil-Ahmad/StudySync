import { useState } from "react";
import { useNavigate, Link } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { GraduationCap } from "lucide-react";
import { login } from "../api/auth";
import { storeTokens } from "../hooks/useAuth";

export default function Login() {
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  const mutation = useMutation({
    mutationFn: login,
    onSuccess: (tokens) => {
      storeTokens(tokens);
      navigate("/dashboard");
    },
  });

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-b from-indigo-50/40 via-white to-white">
      <form
        className="w-full max-w-sm space-y-4 rounded-2xl border border-slate-100 bg-white p-8 shadow-xl"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate({ email, password });
        }}
      >
        <div className="mb-2 flex items-center justify-center gap-2">
          <GraduationCap className="h-7 w-7 text-indigo-600" />
          <span className="text-lg font-bold text-slate-900">
            Study<span className="text-indigo-600">Sync</span>
          </span>
        </div>
        <h1 className="text-center text-xl font-semibold text-slate-900">Log in</h1>
        <input
          id="login-email"
          name="email"
          autoComplete="email"
          className="w-full rounded-lg border border-slate-200 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-indigo-200"
          type="email"
          placeholder="Email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
        />
        <input
          id="login-password"
          name="password"
          autoComplete="current-password"
          className="w-full rounded-lg border border-slate-200 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-indigo-200"
          type="password"
          placeholder="Password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
        />
        {mutation.isError && <p className="text-sm text-red-600">Invalid email or password.</p>}
        <button
          className="w-full rounded-lg bg-indigo-600 py-2 font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          type="submit"
          disabled={mutation.isPending}
        >
          {mutation.isPending ? "Logging in..." : "Log in"}
        </button>
        <p className="text-center text-sm text-slate-600">
          No account?{" "}
          <Link className="font-medium text-indigo-600 hover:underline" to="/signup">
            Sign up
          </Link>
        </p>
      </form>
    </div>
  );
}
