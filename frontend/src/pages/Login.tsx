import { useState } from "react";
import { useNavigate, Link } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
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
    <div className="min-h-screen flex items-center justify-center bg-slate-50">
      <form
        className="w-full max-w-sm space-y-4 rounded-lg bg-white p-8 shadow"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate({ email, password });
        }}
      >
        <h1 className="text-xl font-semibold">Log in</h1>
        <input
          className="w-full rounded border px-3 py-2"
          type="email"
          placeholder="Email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
        />
        <input
          className="w-full rounded border px-3 py-2"
          type="password"
          placeholder="Password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
        />
        {mutation.isError && <p className="text-sm text-red-600">Invalid email or password.</p>}
        <button
          className="w-full rounded bg-slate-900 py-2 text-white disabled:opacity-50"
          type="submit"
          disabled={mutation.isPending}
        >
          {mutation.isPending ? "Logging in..." : "Log in"}
        </button>
        <p className="text-sm text-slate-600">
          No account?{" "}
          <Link className="underline" to="/signup">
            Sign up
          </Link>
        </p>
      </form>
    </div>
  );
}
