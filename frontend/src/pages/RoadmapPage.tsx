import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError, roadmapApi } from "../api/client";
import { LoadingSpinner, StateBanner } from "../components/StateBanner";
import type { RoadmapItem, RoadmapSummary } from "../types/roadmap";

function priorityBadge(level: string): string {
  switch (level) {
    case "critical":
      return "bg-rose-100 text-rose-800 border-rose-200";
    case "high":
      return "bg-amber-100 text-amber-800 border-amber-200";
    case "medium":
      return "bg-blue-100 text-blue-800 border-blue-200";
    default:
      return "bg-emerald-100 text-emerald-800 border-emerald-200";
  }
}

export function RoadmapPage() {
  const navigate = useNavigate();
  const [roadmap, setRoadmap] = useState<RoadmapSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [regenerating, setRegenerating] = useState(false);
  const [banner, setBanner] = useState<{ variant: "success" | "error" | "info"; message: string } | null>(
    null
  );

  const loadRoadmap = useCallback(async () => {
    try {
      const data = await roadmapApi.get();
      setRoadmap(data);
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Failed to load learning roadmap",
      });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadRoadmap();
  }, [loadRoadmap]);

  const handleRegenerate = async () => {
    setRegenerating(true);
    setBanner(null);
    try {
      const data = await roadmapApi.regenerate();
      setRoadmap(data);
      setBanner({
        variant: "success",
        message: `Roadmap v${data.roadmap_version} regenerated in prerequisite-first order.`,
      });
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Failed to regenerate roadmap",
      });
    } finally {
      setRegenerating(false);
    }
  };

  const handleStatusChange = async (
    item: RoadmapItem,
    nextStatus: "pending" | "in_progress" | "completed"
  ) => {
    try {
      await roadmapApi.updateStatus(item.id, nextStatus);
      await loadRoadmap();
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Failed to update step status",
      });
    }
  };

  const handleReassess = async (itemId: string) => {
    try {
      const assessment = await roadmapApi.reassess(itemId);
      navigate(`/assessments?resume=${assessment.id}`);
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Could not start reassessment",
      });
    }
  };

  if (loading) {
    return <LoadingSpinner label="Building prerequisite-first learning roadmap..." />;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Personalized Learning Roadmap</h1>
          <p className="mt-1 text-sm text-slate-600">
            Ordered topologically so foundational prerequisites always appear before dependent
            concepts, with estimated study time and reassessment dates.
          </p>
        </div>
        <button
          type="button"
          onClick={handleRegenerate}
          disabled={regenerating}
          className="rounded-lg border border-academic-700 px-4 py-2 text-xs font-semibold text-academic-700 hover:bg-academic-50 disabled:opacity-50"
        >
          {regenerating ? "Regenerating..." : "Regenerate Roadmap"}
        </button>
      </div>

      {banner && <StateBanner variant={banner.variant} message={banner.message} />}

      {roadmap && roadmap.total_items > 0 && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <div className="bg-white rounded-xl border border-slate-200 p-4">
            <p className="text-xs font-semibold uppercase text-slate-500">Study Steps</p>
            <p className="mt-1 text-xl font-bold text-slate-900">{roadmap.total_items}</p>
          </div>
          <div className="bg-white rounded-xl border border-slate-200 p-4">
            <p className="text-xs font-semibold uppercase text-slate-500">Critical Priorities</p>
            <p className="mt-1 text-xl font-bold text-rose-700">{roadmap.critical_count}</p>
          </div>
          <div className="bg-white rounded-xl border border-slate-200 p-4">
            <p className="text-xs font-semibold uppercase text-slate-500">Est. Total Time</p>
            <p className="mt-1 text-xl font-bold text-slate-900">
              {Math.round((roadmap.total_estimated_minutes / 60) * 10) / 10} hrs
            </p>
          </div>
          <div className="bg-white rounded-xl border border-slate-200 p-4">
            <p className="text-xs font-semibold uppercase text-slate-500">Completed Steps</p>
            <p className="mt-1 text-xl font-bold text-emerald-700">
              {roadmap.completed_count}/{roadmap.total_items}
            </p>
          </div>
        </div>
      )}

      {!roadmap || roadmap.items.length === 0 ? (
        <div className="bg-white rounded-xl border border-slate-200 p-8 text-center text-sm text-slate-500">
          No concepts available for a roadmap yet. Upload study materials and map concepts first.
        </div>
      ) : (
        <div className="space-y-4">
          {roadmap.items.map((item) => (
            <div
              key={item.id}
              className="bg-white rounded-xl border border-slate-200 p-5 space-y-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-academic-700 text-xs font-bold text-white">
                    {item.priority_rank}
                  </span>
                  <h2 className="text-base font-bold text-slate-900">{item.concept_name}</h2>
                  <span
                    className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold capitalize ${priorityBadge(
                      item.priority_level
                    )}`}
                  >
                    {item.priority_level}
                  </span>
                  {item.is_prerequisite && (
                    <span className="rounded-full bg-indigo-50 border border-indigo-200 px-2 py-0.5 text-xs font-medium text-indigo-700">
                      Foundational Prerequisite
                    </span>
                  )}
                </div>

                <div className="text-xs text-slate-500">
                  Est. {item.estimated_study_minutes} min • Reassess by{" "}
                  {new Date(item.reassessment_due_at).toLocaleDateString()}
                </div>
              </div>

              <p className="text-xs text-slate-600">
                <strong>Why prioritized:</strong> {item.reason}
              </p>
              <p className="text-sm text-slate-800">{item.recommended_action}</p>

              {item.suggested_questions.length > 0 && (
                <div className="rounded-lg bg-slate-50 border border-slate-200 p-3 space-y-1">
                  <p className="text-xs font-semibold text-slate-700">
                    Suggested Practice Questions:
                  </p>
                  <ul className="list-disc list-inside text-xs text-slate-600 space-y-0.5">
                    {item.suggested_questions.map((sq) => (
                      <li key={sq.id}>{sq.prompt_text}</li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                <div className="flex items-center gap-2 text-xs">
                  <span className="text-slate-500">Status:</span>
                  {(["pending", "in_progress", "completed"] as const).map((st) => (
                    <button
                      key={st}
                      type="button"
                      onClick={() => handleStatusChange(item, st)}
                      className={`rounded-md border px-2.5 py-1 font-semibold capitalize ${
                        item.status === st
                          ? "border-academic-700 bg-academic-50 text-academic-700"
                          : "border-slate-200 text-slate-600 hover:bg-slate-50"
                      }`}
                    >
                      {st.replace("_", " ")}
                    </button>
                  ))}
                </div>

                <button
                  type="button"
                  onClick={() => handleReassess(item.id)}
                  className="rounded-lg bg-academic-700 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-academic-800"
                >
                  Start Reassessment
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
