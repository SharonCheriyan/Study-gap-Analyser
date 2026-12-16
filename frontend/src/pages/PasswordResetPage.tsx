import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, authApi } from "../api/client";
import { StateBanner } from "../components/StateBanner";

export function PasswordResetPage() {
  const [email, setEmail] = useState("");
  const [token, setToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [devToken, setDevToken] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleRequestReset = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setStatusMessage(null);
    setSubmitting(true);
    try {
      const resp = await authApi.requestPasswordReset(email);
      setStatusMessage(resp.message);
      if (resp.dev_reset_token) {
        setDevToken(resp.dev_reset_token);
        setToken(resp.dev_reset_token);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not request password reset");
    } finally {
      setSubmitting(false);
    }
  };

  const handleConfirmReset = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setStatusMessage(null);
    setSubmitting(true);
    try {
      const resp = await authApi.confirmPasswordReset(token, newPassword);
      setStatusMessage(resp.message);
      setDevToken(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reset password");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center px-4 py-10">
      <div className="w-full max-w-md bg-white rounded-2xl border border-slate-200 shadow-sm p-8 space-y-6">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Reset Password</h1>
          <p className="mt-1 text-sm text-slate-600">
            Request a single-use reset token and set a new password.
          </p>
        </div>

        {error && <StateBanner variant="error" message={error} />}
        {statusMessage && <StateBanner variant="success" message={statusMessage} />}
        {devToken && (
          <StateBanner
            variant="info"
            message={`Development mode reset token (auto-filled below): ${devToken}`}
          />
        )}

        <form onSubmit={handleRequestReset} className="space-y-3 border-b border-slate-200 pb-5">
          <label htmlFor="reset_email" className="block text-sm font-medium text-slate-700">
            1. Account Email
          </label>
          <input
            id="reset_email"
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="student@university.edu"
            className="w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm"
          />
          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-lg border border-academic-700 px-4 py-2 text-sm font-semibold text-academic-700 hover:bg-academic-50 transition"
          >
            Request reset token
          </button>
        </form>

        <form onSubmit={handleConfirmReset} className="space-y-3">
          <div>
            <label htmlFor="reset_token" className="block text-sm font-medium text-slate-700">
              2. Reset Token
            </label>
            <input
              id="reset_token"
              type="text"
              required
              value={token}
              onChange={(e) => setToken(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="new_password" className="block text-sm font-medium text-slate-700">
              New Password (min 8 chars, letters + digits)
            </label>
            <input
              id="new_password"
              type="password"
              required
              minLength={8}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-lg bg-academic-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-academic-800 transition"
          >
            Confirm new password
          </button>
        </form>

        <p className="text-center text-sm text-slate-600">
          <Link to="/login" className="font-semibold text-academic-700 hover:underline">
            Back to sign in
          </Link>
        </p>
      </div>
    </div>
  );
}
