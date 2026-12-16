import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ApiError, dashboardApi } from "../api/client";
import { LoadingSpinner, StateBanner } from "../components/StateBanner";
import { useAuth } from "../context/AuthContext";
import type { DashboardSummary } from "../types/documents";

export function DashboardPage() {
  const { profile } = useAuth();
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    dashboardApi
      .summary()
      .then((data) => {
        if (active) setSummary(data);
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof ApiError ? err.message : "Unable to load dashboard metrics");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const subjectChartData = (summary?.subject_mastery ?? []).map((s) => ({
    name: s.subject,
    mastery: Math.round(s.average_mastery * 100),
  }));

  const topicChartData = (summary?.topic_mastery ?? []).map((t) => ({
    name: t.topic_name.length > 18 ? `${t.topic_name.slice(0, 17)}…` : t.topic_name,
    mastery: Math.round(t.average_mastery * 100),
  }));

  const progressChartData = (summary?.mastery_progress ?? []).map((p, idx) => ({
    step: `#${idx + 1}`,
    mastery: Math.round(p.bkt_p_mastery * 100),
    concept: p.concept_name,
  }));

  return (
    <div className="space-y-6">
      <div className="bg-white rounded-xl border border-slate-200 p-6">
        <h1 className="text-2xl font-bold text-slate-900">
          Welcome, {profile?.full_name ?? "Student"}
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          {summary && summary.uploaded_documents_count > 0
            ? `You have ${summary.uploaded_documents_count} uploaded study material(s) with ${summary.extracted_topics_count} extracted topic(s) and ${summary.extracted_concepts_count} concept(s).`
            : "Your academic diagnostic workspace is ready. Upload lecture PDFs, PowerPoint decks, or syllabi to extract topics and begin diagnostic assessments."}
        </p>
        <div className="mt-4 flex flex-wrap gap-3">
          <Link
            to="/documents"
            className="rounded-lg bg-academic-700 px-4 py-2 text-sm font-semibold text-white hover:bg-academic-800 transition"
          >
            Study Materials Pipeline
          </Link>
          <Link
            to="/assessments"
            className="rounded-lg border border-academic-700 px-4 py-2 text-sm font-semibold text-academic-700 hover:bg-academic-50 transition"
          >
            Start Diagnostic
          </Link>
          <Link
            to="/graph"
            className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 transition"
          >
            Knowledge Graph
          </Link>
          <Link
            to="/roadmap"
            className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 transition"
          >
            Learning Roadmap
          </Link>
        </div>
      </div>

      {error && <StateBanner variant="error" message={error} />}

      {loading ? (
        <LoadingSpinner label="Loading workspace summary..." />
      ) : (
        <>
          {/* Core KPI Cards */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div className="bg-white rounded-xl border border-slate-200 p-5">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Overall Mastery
              </p>
              <p className="mt-2 text-2xl font-bold text-slate-900">
                {summary?.overall_mastery !== null && summary?.overall_mastery !== undefined
                  ? `${Math.round(summary.overall_mastery * 100)}%`
                  : "—"}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {summary?.overall_mastery !== null && summary?.overall_mastery !== undefined
                  ? "Mean BKT mastery across assessed concepts."
                  : "Calculated after your first diagnostic assessment."}
              </p>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-5">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Confirmed Root Causes
              </p>
              <p className="mt-2 text-2xl font-bold text-slate-900">
                {summary?.confirmed_root_causes_count ?? 0}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Requires multi-observation diagnostic evidence.
              </p>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-5">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Uploaded Materials
              </p>
              <p className="mt-2 text-2xl font-bold text-slate-900">
                {summary?.uploaded_documents_count ?? 0}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {summary?.processed_documents_count ?? 0} processed •{" "}
                {summary?.extracted_topics_count ?? 0} topic(s) •{" "}
                {summary?.extracted_concepts_count ?? 0} concept(s)
              </p>
            </div>
          </div>

          {/* Analytics Charts (shown only when real assessment mastery exists) */}
          {(subjectChartData.length > 0 || topicChartData.length > 0 || progressChartData.length > 0) && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {subjectChartData.length > 0 && (
                <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
                  <h2 className="text-sm font-semibold text-slate-900">Subject-Wise Mastery (%)</h2>
                  <div className="h-56 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={subjectChartData}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                        <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                        <YAxis domain={[0, 100]} unit="%" tick={{ fontSize: 11 }} />
                        <Tooltip />
                        <Bar dataKey="mastery" name="Mastery %" fill="#2454a4" radius={[6, 6, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              )}

              {topicChartData.length > 0 && (
                <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
                  <h2 className="text-sm font-semibold text-slate-900">Topic-Wise Mastery (%)</h2>
                  <div className="h-56 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={topicChartData}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                        <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                        <YAxis domain={[0, 100]} unit="%" tick={{ fontSize: 11 }} />
                        <Tooltip />
                        <Bar dataKey="mastery" name="Mastery %" fill="#10b981" radius={[6, 6, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              )}

              {progressChartData.length > 0 && (
                <div className="lg:col-span-2 bg-white rounded-xl border border-slate-200 p-5 space-y-3">
                  <h2 className="text-sm font-semibold text-slate-900">
                    Learning Progress Trajectory
                  </h2>
                  <div className="h-56 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={progressChartData}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                        <XAxis dataKey="step" tick={{ fontSize: 11 }} />
                        <YAxis domain={[0, 100]} unit="%" tick={{ fontSize: 11 }} />
                        <Tooltip />
                        <Line
                          type="monotone"
                          dataKey="mastery"
                          name="BKT Mastery %"
                          stroke="#2454a4"
                          strokeWidth={2.5}
                        />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Strong & Weak Concepts + Root-Cause & Revisions */}
          {((summary?.strong_concepts?.length ?? 0) > 0 ||
            (summary?.weak_concepts?.length ?? 0) > 0 ||
            (summary?.upcoming_revisions?.length ?? 0) > 0 ||
            (summary?.recent_assessments?.length ?? 0) > 0) && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
                <h2 className="text-sm font-semibold text-slate-900">Strong vs. Weak Concepts</h2>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
                  <div>
                    <p className="font-semibold text-emerald-700 mb-1.5">Strong Concepts</p>
                    {(summary?.strong_concepts ?? []).length === 0 ? (
                      <p className="text-slate-500">None confirmed strong yet.</p>
                    ) : (
                      <ul className="space-y-1">
                        {summary?.strong_concepts?.map((c) => (
                          <li key={c.concept_id} className="flex justify-between">
                            <span>{c.concept_name}</span>
                            <span className="font-semibold text-emerald-700">
                              {Math.round(c.bkt_p_mastery * 100)}%
                            </span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                  <div>
                    <p className="font-semibold text-rose-700 mb-1.5">Weak Concepts</p>
                    {(summary?.weak_concepts ?? []).length === 0 ? (
                      <p className="text-slate-500">No weak concepts detected.</p>
                    ) : (
                      <ul className="space-y-1">
                        {summary?.weak_concepts?.map((c) => (
                          <li key={c.concept_id} className="flex justify-between">
                            <span>{c.concept_name}</span>
                            <span className="font-semibold text-rose-700">
                              {Math.round(c.bkt_p_mastery * 100)}%
                            </span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>
              </div>

              <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
                <div className="flex items-center justify-between">
                  <h2 className="text-sm font-semibold text-slate-900">Upcoming Revision Tasks</h2>
                  <Link to="/roadmap" className="text-xs font-semibold text-academic-700 hover:underline">
                    Full Roadmap
                  </Link>
                </div>
                {(summary?.upcoming_revisions ?? []).length === 0 ? (
                  <p className="text-xs text-slate-500">No revision tasks scheduled yet.</p>
                ) : (
                  <ul className="divide-y divide-slate-100 text-xs">
                    {summary?.upcoming_revisions?.map((rev) => (
                      <li key={rev.id} className="py-2 flex items-center justify-between gap-2">
                        <span className="font-medium text-slate-800">
                          {rev.concept_name}{" "}
                          <span className="uppercase text-slate-500">({rev.priority_level})</span>
                        </span>
                        <span className="text-slate-500">
                          {rev.estimated_study_minutes}m • Due{" "}
                          {new Date(rev.reassessment_due_at).toLocaleDateString()}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}

          {/* Documents & Extracted Topics */}
          {summary && summary.uploaded_documents_count > 0 && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
                <div className="flex items-center justify-between">
                  <h2 className="text-sm font-semibold text-slate-900">Recent Study Materials</h2>
                  <Link to="/documents" className="text-xs font-semibold text-academic-700 hover:underline">
                    Manage all
                  </Link>
                </div>
                <ul className="divide-y divide-slate-100">
                  {summary.recent_documents.map((doc) => (
                    <li key={doc.id} className="py-2.5 flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <Link
                          to={`/documents?doc=${doc.id}`}
                          className="text-sm font-medium text-academic-700 hover:underline block truncate"
                        >
                          {doc.title}
                        </Link>
                        <p className="text-xs text-slate-500">
                          {doc.topic_count} topic(s) • {doc.concept_count} concept(s)
                        </p>
                      </div>
                      <span className="text-xs font-semibold capitalize text-slate-600">
                        {doc.processing_status}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>

              <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
                <h2 className="text-sm font-semibold text-slate-900">
                  Available Extracted Topics ({summary.extracted_topics_count})
                </h2>
                {summary.available_topics.length === 0 ? (
                  <p className="text-xs text-slate-500">No topics extracted yet.</p>
                ) : (
                  <div className="flex flex-wrap gap-2">
                    {summary.available_topics.map((topic) => (
                      <span
                        key={topic.id}
                        className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-800"
                      >
                        {topic.name}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
