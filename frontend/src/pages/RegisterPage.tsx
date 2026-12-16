import { FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError } from "../api/client";
import { StateBanner } from "../components/StateBanner";
import { useAuth } from "../context/AuthContext";

export function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [university, setUniversity] = useState("");
  const [degreeProgram, setDegreeProgram] = useState("");
  const [semesterOrYear, setSemesterOrYear] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await register({
        email,
        password,
        full_name: fullName,
        university: university || undefined,
        degree_program: degreeProgram || undefined,
        semester_or_year: semesterOrYear || undefined,
      });
      navigate("/");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Registration failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center px-4 py-10">
      <div className="w-full max-w-lg bg-white rounded-2xl border border-slate-200 shadow-sm p-8 space-y-6">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Create your student account</h1>
          <p className="mt-1 text-sm text-slate-600">
            Your uploaded materials, knowledge graphs, and diagnostic history are kept strictly private.
          </p>
        </div>

        {error && <StateBanner variant="error" message={error} />}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="sm:col-span-2">
              <label htmlFor="full_name" className="block text-sm font-medium text-slate-700">
                Full Name
              </label>
              <input
                id="full_name"
                type="text"
                required
                minLength={2}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm focus:border-academic-600 focus:outline-none"
              />
            </div>

            <div className="sm:col-span-2">
              <label htmlFor="reg_email" className="block text-sm font-medium text-slate-700">
                Email Address
              </label>
              <input
                id="reg_email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm focus:border-academic-600 focus:outline-none"
              />
            </div>

            <div className="sm:col-span-2">
              <label htmlFor="reg_password" className="block text-sm font-medium text-slate-700">
                Password (min 8 chars, letters + digits)
              </label>
              <input
                id="reg_password"
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm focus:border-academic-600 focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="university" className="block text-sm font-medium text-slate-700">
                University (Optional)
              </label>
              <input
                id="university"
                type="text"
                value={university}
                onChange={(e) => setUniversity(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm focus:border-academic-600 focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="semester" className="block text-sm font-medium text-slate-700">
                Semester / Year (Optional)
              </label>
              <input
                id="semester"
                type="text"
                placeholder="e.g., Year 2"
                value={semesterOrYear}
                onChange={(e) => setSemesterOrYear(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm focus:border-academic-600 focus:outline-none"
              />
            </div>

            <div className="sm:col-span-2">
              <label htmlFor="degree" className="block text-sm font-medium text-slate-700">
                Degree Program (Optional)
              </label>
              <input
                id="degree"
                type="text"
                placeholder="e.g., B.Tech Computer Science"
                value={degreeProgram}
                onChange={(e) => setDegreeProgram(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm focus:border-academic-600 focus:outline-none"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-lg bg-academic-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-academic-800 disabled:opacity-60 transition"
          >
            {submitting ? "Creating account..." : "Create student account"}
          </button>
        </form>

        <p className="text-center text-sm text-slate-600">
          Already registered?{" "}
          <Link to="/login" className="font-semibold text-academic-700 hover:underline">
            Sign in
          </Link>
        </p>
      </div>
    </div>
  );
}
