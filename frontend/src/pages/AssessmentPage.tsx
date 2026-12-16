import { FormEvent, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ApiError, assessmentsApi, conceptsApi } from "../api/client";
import { LoadingSpinner, StateBanner } from "../components/StateBanner";
import type {
  AssessmentDetail,
  AssessmentSummary,
  NextQuestionPayload,
  SubmitResponseResult,
} from "../types/assessments";
import type { ConceptDetail } from "../types/knowledgeGraph";

const BLOOM_NAMES: Record<number, string> = {
  1: "Remember",
  2: "Understand",
  3: "Apply",
  4: "Analyze",
  5: "Evaluate",
  6: "Create",
};

export function AssessmentPage() {
  const [searchParams] = useSearchParams();
  const [history, setHistory] = useState<AssessmentSummary[]>([]);
  const [concepts, setConcepts] = useState<ConceptDetail[]>([]);
  const [loading, setLoading] = useState(true);

  const [mode, setMode] = useState<"diagnostic" | "adaptive" | "reassessment">("adaptive");
  const [selectedConceptId, setSelectedConceptId] = useState("");
  const [starting, setStarting] = useState(false);

  const [activeAssessment, setActiveAssessment] = useState<AssessmentSummary | null>(null);
  const [nextPayload, setNextPayload] = useState<NextQuestionPayload | null>(null);
  const [answerInput, setAnswerInput] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [lastFeedback, setLastFeedback] = useState<SubmitResponseResult | null>(null);
  const [detailView, setDetailView] = useState<AssessmentDetail | null>(null);
  const [banner, setBanner] = useState<{ variant: "success" | "error" | "info"; message: string } | null>(
    null
  );

  const loadHistory = useCallback(async () => {
    try {
      const [hList, cList] = await Promise.all([assessmentsApi.list(), conceptsApi.list()]);
      setHistory(hList);
      setConcepts(cList);
      const resumeId = searchParams.get("resume");
      if (resumeId) {
        const match = hList.find((item) => item.id === resumeId);
        if (match && match.status === "in_progress") {
          setActiveAssessment(match);
          const next = await assessmentsApi.nextQuestion(match.id);
          setNextPayload(next);
        }
      }
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Failed to load assessment history",
      });
    } finally {
      setLoading(false);
    }
  }, [searchParams]);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  const fetchNext = async (assessmentId: string) => {
    setLastFeedback(null);
    setAnswerInput("");
    const next = await assessmentsApi.nextQuestion(assessmentId);
    setNextPayload(next);
  };

  const handleStart = async (e: FormEvent) => {
    e.preventDefault();
    setStarting(true);
    setBanner(null);
    setDetailView(null);
    try {
      const created = await assessmentsApi.start({
        mode,
        target_concept_ids: selectedConceptId ? [selectedConceptId] : [],
      });
      setActiveAssessment(created);
      await fetchNext(created.id);
      await loadHistory();
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Could not start assessment",
      });
    } finally {
      setStarting(false);
    }
  };

  const handleResume = async (summary: AssessmentSummary) => {
    setBanner(null);
    setDetailView(null);
    if (summary.status === "in_progress") {
      setActiveAssessment(summary);
      await fetchNext(summary.id);
    } else {
      const detail = await assessmentsApi.getDetail(summary.id);
      setActiveAssessment(null);
      setDetailView(detail);
    }
  };

  const handleSubmitAnswer = async (e: FormEvent) => {
    e.preventDefault();
    if (!activeAssessment || !nextPayload?.question) return;
    setSubmitting(true);
    setBanner(null);
    try {
      const result = await assessmentsApi.submitResponse(activeAssessment.id, {
        question_id: nextPayload.question.id,
        answer: answerInput,
      });
      setLastFeedback(result);
      await loadHistory();
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Could not evaluate response",
      });
    } finally {
      setSubmitting(false);
    }
  };

  const handleComplete = async () => {
    if (!activeAssessment) return;
    try {
      await assessmentsApi.complete(activeAssessment.id);
      const detail = await assessmentsApi.getDetail(activeAssessment.id);
      setActiveAssessment(null);
      setNextPayload(null);
      setLastFeedback(null);
      setDetailView(detail);
      setBanner({ variant: "success", message: "Assessment completed." });
      await loadHistory();
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Could not complete assessment",
      });
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Adaptive Diagnostic Assessments</h1>
        <p className="mt-1 text-sm text-slate-600">
          Assess concept understanding with difficulty adaptation and automatic prerequisite probing.
          Deterministic grading is used for objective/numerical items and structured rubrics for
          descriptive responses.
        </p>
      </div>

      {banner && <StateBanner variant={banner.variant} message={banner.message} />}

      {/* Active Assessment Runner */}
      {activeAssessment && nextPayload ? (
        <div className="bg-white rounded-xl border border-slate-200 p-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-3">
            <div>
              <span className="text-xs font-semibold uppercase tracking-wide text-academic-700">
                {activeAssessment.mode} session • Target Difficulty {nextPayload.target_difficulty}/5
              </span>
              <p className="mt-0.5 text-xs text-slate-600">{nextPayload.adaptation_reason}</p>
            </div>
            <button
              type="button"
              onClick={handleComplete}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              Finish Assessment
            </button>
          </div>

          {!nextPayload.has_next || !nextPayload.question ? (
            <div className="py-6 text-center space-y-3">
              <p className="text-sm font-semibold text-slate-800">
                {nextPayload.adaptation_reason}
              </p>
              <button
                type="button"
                onClick={handleComplete}
                className="rounded-lg bg-academic-700 px-5 py-2 text-sm font-semibold text-white hover:bg-academic-800"
              >
                Complete &amp; View Summary
              </button>
            </div>
          ) : lastFeedback ? (
            <div className="space-y-4">
              <div
                className={`rounded-xl border p-5 space-y-3 ${
                  lastFeedback.evaluation.is_correct
                    ? "border-emerald-200 bg-emerald-50/50"
                    : "border-amber-200 bg-amber-50/50"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-base font-bold text-slate-900">
                    {lastFeedback.evaluation.is_correct ? "Correct" : "Needs Review"} — Score:{" "}
                    {Math.round(lastFeedback.evaluation.score * 100)}%
                  </h2>
                  <span className="text-xs font-medium text-slate-600">
                    Method: {lastFeedback.evaluation.grading_method} • Confidence:{" "}
                    {Math.round(lastFeedback.evaluation.confidence_level * 100)}%
                  </span>
                </div>
                <p className="text-sm text-slate-800">
                  {lastFeedback.evaluation.supporting_explanation}
                </p>

                {lastFeedback.evaluation.correct_criteria_json.length > 0 && (
                  <p className="text-xs text-emerald-800">
                    <strong>Satisfied Criteria:</strong>{" "}
                    {lastFeedback.evaluation.correct_criteria_json.join("; ")}
                  </p>
                )}
                {lastFeedback.evaluation.missing_criteria_json.length > 0 && (
                  <p className="text-xs text-rose-800">
                    <strong>Missing Criteria:</strong>{" "}
                    {lastFeedback.evaluation.missing_criteria_json.join("; ")}
                  </p>
                )}
                {lastFeedback.evaluation.detected_misconceptions_json.length > 0 && (
                  <p className="text-xs text-amber-900">
                    <strong>Observed Misconception / Error:</strong>{" "}
                    {lastFeedback.evaluation.detected_misconceptions_json.join("; ")}
                  </p>
                )}
              </div>

              <div className="flex justify-end gap-3">
                <button
                  type="button"
                  onClick={() => fetchNext(activeAssessment.id)}
                  className="rounded-lg bg-academic-700 px-5 py-2 text-sm font-semibold text-white hover:bg-academic-800"
                >
                  Next Adaptive Question
                </button>
              </div>
            </div>
          ) : (
            <form onSubmit={handleSubmitAnswer} className="space-y-4">
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="rounded bg-academic-100 px-2 py-0.5 font-semibold text-academic-700 uppercase">
                  {nextPayload.question.question_type.replace("_", " ")}
                </span>
                <span className="rounded bg-slate-100 px-2 py-0.5 font-medium text-slate-700">
                  Bloom: {BLOOM_NAMES[nextPayload.question.bloom_level] ?? nextPayload.question.bloom_level}
                </span>
                <span className="text-slate-500">
                  Concept: <strong>{nextPayload.question.concept_name ?? "Concept"}</strong> • Diff{" "}
                  {nextPayload.question.difficulty}/5
                </span>
              </div>

              <p className="text-base font-semibold text-slate-900">
                {nextPayload.question.prompt_text}
              </p>

              {nextPayload.question.question_type === "mcq" &&
              nextPayload.question.options_json.length > 0 ? (
                <div className="space-y-2">
                  {nextPayload.question.options_json.map((opt, idx) => (
                    <label
                      key={idx}
                      className={`flex items-center gap-3 rounded-lg border px-4 py-2.5 text-sm cursor-pointer ${
                        answerInput === opt
                          ? "border-academic-700 bg-academic-50"
                          : "border-slate-200 hover:bg-slate-50"
                      }`}
                    >
                      <input
                        type="radio"
                        name="mcq_option"
                        value={opt}
                        checked={answerInput === opt}
                        onChange={(e) => setAnswerInput(e.target.value)}
                        required
                      />
                      <span>{opt}</span>
                    </label>
                  ))}
                </div>
              ) : nextPayload.question.question_type === "true_false" ? (
                <div className="flex gap-3">
                  {["true", "false"].map((val) => (
                    <button
                      key={val}
                      type="button"
                      onClick={() => setAnswerInput(val)}
                      className={`rounded-lg border px-6 py-2.5 text-sm font-semibold capitalize ${
                        answerInput === val
                          ? "border-academic-700 bg-academic-50 text-academic-700"
                          : "border-slate-300 text-slate-700 hover:bg-slate-50"
                      }`}
                    >
                      {val}
                    </button>
                  ))}
                </div>
              ) : nextPayload.question.question_type === "numerical" ||
                nextPayload.question.question_type === "fill_blank" ? (
                <input
                  type="text"
                  required
                  value={answerInput}
                  onChange={(e) => setAnswerInput(e.target.value)}
                  placeholder={
                    nextPayload.question.question_type === "numerical"
                      ? "Enter numeric value..."
                      : "Enter missing term..."
                  }
                  className="w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm"
                />
              ) : nextPayload.question.question_type === "coding" ? (
                <div className="space-y-1.5">
                  <label className="block text-xs font-semibold text-slate-600">
                    Python / Code Solution
                  </label>
                  <textarea
                    rows={8}
                    required
                    spellCheck={false}
                    value={answerInput}
                    onChange={(e) => setAnswerInput(e.target.value)}
                    placeholder="# Write your solution code here..."
                    className="w-full rounded-lg border border-slate-300 bg-slate-950 text-slate-100 font-mono px-3.5 py-2.5 text-sm focus:border-academic-600 focus:outline-none"
                  />
                </div>
              ) : (
                <textarea
                  rows={4}
                  required
                  value={answerInput}
                  onChange={(e) => setAnswerInput(e.target.value)}
                  placeholder="Write your explanation or solution steps..."
                  className="w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm"
                />
              )}

              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={submitting || !answerInput}
                  className="rounded-lg bg-academic-700 px-5 py-2 text-sm font-semibold text-white hover:bg-academic-800 disabled:opacity-50"
                >
                  {submitting ? "Evaluating..." : "Submit Answer"}
                </button>
              </div>
            </form>
          )}
        </div>
      ) : (
        /* Launcher Form */
        <form
          onSubmit={handleStart}
          className="bg-white rounded-xl border border-slate-200 p-6 space-y-4"
        >
          <h2 className="text-base font-bold text-slate-900">Start New Assessment</h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor="assess_mode" className="block text-xs font-medium text-slate-700">
                Assessment Mode
              </label>
              <select
                id="assess_mode"
                value={mode}
                onChange={(e) =>
                  setMode(e.target.value as "diagnostic" | "adaptive" | "reassessment")
                }
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
              >
                <option value="adaptive">Adaptive (Prerequisite Drill-Down)</option>
                <option value="diagnostic">Initial Diagnostic</option>
                <option value="reassessment">Reassessment Check</option>
              </select>
            </div>
            <div>
              <label htmlFor="assess_concept" className="block text-xs font-medium text-slate-700">
                Focus Concept (Optional)
              </label>
              <select
                id="assess_concept"
                value={selectedConceptId}
                onChange={(e) => setSelectedConceptId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
              >
                <option value="">All Validated Concepts</option>
                {concepts.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <button
            type="submit"
            disabled={starting}
            className="rounded-lg bg-academic-700 px-5 py-2 text-sm font-semibold text-white hover:bg-academic-800 disabled:opacity-50"
          >
            {starting ? "Starting..." : "Begin Assessment"}
          </button>
        </form>
      )}

      {/* Completed Assessment Breakdown */}
      {detailView && (
        <div className="bg-white rounded-xl border border-slate-200 p-6 space-y-4">
          <div className="flex items-center justify-between border-b border-slate-200 pb-3">
            <div>
              <h2 className="text-base font-bold text-slate-900">
                Assessment Summary ({detailView.assessment.mode})
              </h2>
              <p className="text-xs text-slate-500">
                {detailView.assessment.response_count} question(s) • Average Score:{" "}
                {detailView.assessment.average_score !== null
                  ? `${Math.round(detailView.assessment.average_score * 100)}%`
                  : "—"}
              </p>
            </div>
            <button
              type="button"
              onClick={() => setDetailView(null)}
              className="text-xs font-semibold text-slate-600 hover:underline"
            >
              Close
            </button>
          </div>
          <div className="space-y-3">
            {detailView.responses.map((item) => (
              <div key={item.response_id} className="rounded-lg border border-slate-200 p-3.5 text-xs space-y-1">
                <div className="flex justify-between font-semibold text-slate-800">
                  <span>
                    {item.concept_name ?? "Concept"}: {item.prompt_text}
                  </span>
                  <span>
                    {item.evaluation ? `${Math.round(item.evaluation.score * 100)}%` : "Ungraded"}
                  </span>
                </div>
                {item.evaluation && (
                  <p className="text-slate-600">{item.evaluation.supporting_explanation}</p>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Assessment History */}
      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-200">
          <h2 className="text-base font-semibold text-slate-900">Assessment History</h2>
        </div>
        {loading ? (
          <LoadingSpinner label="Loading assessment history..." />
        ) : history.length === 0 ? (
          <div className="p-6 text-center text-sm text-slate-500">
            No assessments started yet.
          </div>
        ) : (
          <div className="divide-y divide-slate-200">
            {history.map((a) => (
              <div
                key={a.id}
                className="px-6 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs"
              >
                <div>
                  <p className="font-semibold text-slate-900 capitalize">
                    {a.mode} Assessment ({a.status.replace("_", " ")})
                  </p>
                  <p className="text-slate-500">
                    {a.response_count} response(s) • Average:{" "}
                    {a.average_score !== null ? `${Math.round(a.average_score * 100)}%` : "—"} •
                    Started {new Date(a.started_at).toLocaleString()}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => handleResume(a)}
                  className="rounded-lg border border-academic-700 px-3 py-1.5 font-semibold text-academic-700 hover:bg-academic-50"
                >
                  {a.status === "in_progress" ? "Resume" : "View Breakdown"}
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
