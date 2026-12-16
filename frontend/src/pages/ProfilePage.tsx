import { FormEvent, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError, profileApi, tokenStorage } from "../api/client";
import { LoadingSpinner, StateBanner } from "../components/StateBanner";
import { useAuth } from "../context/AuthContext";

export function ProfilePage() {
  const { profile, refreshProfile } = useAuth();
  const navigate = useNavigate();

  const [fullName, setFullName] = useState("");
  const [university, setUniversity] = useState("");
  const [degreeProgram, setDegreeProgram] = useState("");
  const [semesterOrYear, setSemesterOrYear] = useState("");
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<{ variant: "success" | "error"; message: string } | null>(
    null
  );

  useEffect(() => {
    if (profile) {
      setFullName(profile.full_name);
      setUniversity(profile.university ?? "");
      setDegreeProgram(profile.degree_program ?? "");
      setSemesterOrYear(profile.semester_or_year ?? "");
    }
  }, [profile]);

  if (!profile) {
    return <LoadingSpinner label="Loading student profile..." />;
  }

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setFeedback(null);
    try {
      await profileApi.update({
        full_name: fullName,
        university: university || null,
        degree_program: degreeProgram || null,
        semester_or_year: semesterOrYear || null,
      });
      await refreshProfile();
      setFeedback({ variant: "success", message: "Student profile updated successfully." });
    } catch (err) {
      setFeedback({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Failed to update profile",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleClearStudyData = async () => {
    if (
      !window.confirm(
        "Remove all uploaded study documents, concepts, assessments, and progress while keeping your account?"
      )
    ) {
      return;
    }
    try {
      const res = await profileApi.deleteData(false);
      setFeedback({
        variant: "success",
        message: res.message || "All study data cleared while keeping your account.",
      });
    } catch (err) {
      setFeedback({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Failed to clear study data",
      });
    }
  };

  const handleDeleteAccount = async () => {
    if (!window.confirm("Permanently delete your account and all uploaded study data?")) {
      return;
    }
    try {
      await profileApi.deleteData(true);
      tokenStorage.clear();
      navigate("/login");
    } catch (err) {
      setFeedback({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Failed to delete account",
      });
    }
  };

  return (
    <div className="space-y-6 max-w-2xl">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Student Profile</h1>
        <p className="text-sm text-slate-600">
          Manage your academic details and privacy controls.
        </p>
      </div>

      {feedback && <StateBanner variant={feedback.variant} message={feedback.message} />}

      <form
        onSubmit={handleSave}
        className="bg-white rounded-xl border border-slate-200 p-6 space-y-4"
      >
        <div>
          <label className="block text-xs font-semibold uppercase tracking-wide text-slate-500">
            Account Email
          </label>
          <p className="mt-1 text-sm font-medium text-slate-900">{profile.email}</p>
        </div>

        <div>
          <label htmlFor="profile_name" className="block text-sm font-medium text-slate-700">
            Full Name
          </label>
          <input
            id="profile_name"
            type="text"
            required
            minLength={2}
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm"
          />
        </div>

        <div>
          <label htmlFor="profile_uni" className="block text-sm font-medium text-slate-700">
            University
          </label>
          <input
            id="profile_uni"
            type="text"
            value={university}
            onChange={(e) => setUniversity(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm"
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label htmlFor="profile_degree" className="block text-sm font-medium text-slate-700">
              Degree Program
            </label>
            <input
              id="profile_degree"
              type="text"
              value={degreeProgram}
              onChange={(e) => setDegreeProgram(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="profile_term" className="block text-sm font-medium text-slate-700">
              Semester / Year
            </label>
            <input
              id="profile_term"
              type="text"
              value={semesterOrYear}
              onChange={(e) => setSemesterOrYear(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm"
            />
          </div>
        </div>

        <button
          type="submit"
          disabled={saving}
          className="rounded-lg bg-academic-700 px-4 py-2 text-sm font-semibold text-white hover:bg-academic-800 disabled:opacity-60 transition"
        >
          {saving ? "Saving..." : "Save changes"}
        </button>
      </form>

      <div className="bg-white rounded-xl border border-rose-200 p-6 space-y-3">
        <h2 className="text-base font-semibold text-rose-800">Privacy & Account Deletion</h2>
        <p className="text-sm text-slate-600">
          You can clear all uploaded study data while keeping your student account, or permanently
          delete your entire account.
        </p>
        <div className="flex flex-wrap gap-3">
          <button
            type="button"
            onClick={handleClearStudyData}
            className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-2 text-sm font-semibold text-amber-800 hover:bg-amber-100 transition"
          >
            Clear study data (keep account)
          </button>
          <button
            type="button"
            onClick={handleDeleteAccount}
            className="rounded-lg border border-rose-300 bg-rose-50 px-4 py-2 text-sm font-semibold text-rose-700 hover:bg-rose-100 transition"
          >
            Delete my account & all data
          </button>
        </div>
      </div>
    </div>
  );
}
