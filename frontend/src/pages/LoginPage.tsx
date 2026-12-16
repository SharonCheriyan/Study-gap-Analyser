import { FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError } from "../api/client";
import { StateBanner } from "../components/StateBanner";
import { useAuth } from "../context/AuthContext";

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await login(email, password);
      navigate("/");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to sign in");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center px-4">
      <div className="w-full max-w-md bg-white rounded-2xl border border-slate-200 shadow-sm p-8 space-y-6">
        <div>
          <span className="inline-block rounded-full bg-academic-100 px-3 py-1 text-xs font-semibold text-academic-700">
            Academic Diagnostic Platform
          </span>
          <h1 className="mt-3 text-2xl font-bold text-slate-900">Sign in to StudyGap AI</h1>
          <p className="mt-1 text-sm text-slate-600">
            Access your study materials, concept graph, and diagnostic assessments.
          </p>
        </div>

        {error && <StateBanner variant="error" message={error} />}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="email" className="block text-sm font-medium text-slate-700">
              University Email
            </label>
            <input
              id="email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="student@university.edu"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm focus:border-academic-600 focus:outline-none focus:ring-2 focus:ring-academic-100"
            />
          </div>

          <div>
            <div className="flex items-center justify-between">
              <label htmlFor="password" className="block text-sm font-medium text-slate-700">
                Password
              </label>
              <Link
                to="/reset-password"
                className="text-xs font-medium text-academic-600 hover:underline"
              >
                Forgot password?
              </Link>
            </div>
            <input
              id="password"
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm focus:border-academic-600 focus:outline-none focus:ring-2 focus:ring-academic-100"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-lg bg-academic-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-academic-800 disabled:opacity-60 transition"
          >
            {submitting ? "Signing in..." : "Sign in"}
          </button>
        </form>

        <p className="text-center text-sm text-slate-600">
          New student?{" "}
          <Link to="/register" className="font-semibold text-academic-700 hover:underline">
            Create an account
          </Link>
        </p>
      </div>
    </div>
  );
}
