import { FormEvent, useCallback, useEffect, useState } from "react";
import { ApiError, conceptsApi, questionsApi } from "../api/client";
import { LoadingSpinner, StateBanner } from "../components/StateBanner";
import type { ConceptDetail } from "../types/knowledgeGraph";
import type { QuestionItem } from "../types/questions";

const QUESTION_TYPES = [
  { value: "mcq", label: "MCQ" },
  { value: "true_false", label: "True / False" },
  { value: "fill_blank", label: "Fill in the Blank" },
  { value: "short_answer", label: "Short Answer" },
  { value: "long_descriptive", label: "Long Descriptive" },
  { value: "numerical", label: "Numerical" },
  { value: "application", label: "Application-Based" },
  { value: "problem_solving", label: "Problem Solving" },
  { value: "coding", label: "Coding" },
];

const BLOOM_LABELS: Record<number, string> = {
  1: "1. Remember",
  2: "2. Understand",
  3: "3. Apply",
  4: "4. Analyze",
  5: "5. Evaluate",
  6: "6. Create",
};

export function QuestionBankPage() {
  const [questions, setQuestions] = useState<QuestionItem[]>([]);
  const [concepts, setConcepts] = useState<ConceptDetail[]>([]);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);

  const [selectedConceptId, setSelectedConceptId] = useState("");
  const [filterType, setFilterType] = useState("");
  const [includeInactive, setIncludeInactive] = useState(false);

  const [selectedTypes, setSelectedTypes] = useState<string[]>([
    "mcq",
    "true_false",
    "short_answer",
  ]);
  const [questionsPerConcept, setQuestionsPerConcept] = useState(3);
  const [revealedIds, setRevealedIds] = useState<Set<string>>(new Set());
  const [banner, setBanner] = useState<{ variant: "success" | "error" | "info"; message: string } | null>(
    null
  );

  const loadData = useCallback(async () => {
    try {
      const [qList, cList] = await Promise.all([
        questionsApi.list({
          conceptId: selectedConceptId || undefined,
          questionType: filterType || undefined,
          includeInactive,
        }),
        conceptsApi.list(),
      ]);
      setQuestions(qList);
      setConcepts(cList);
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Failed to load question bank",
      });
    } finally {
      setLoading(false);
    }
  }, [selectedConceptId, filterType, includeInactive]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const toggleType = (value: string) => {
    setSelectedTypes((prev) =>
      prev.includes(value) ? prev.filter((item) => item !== value) : [...prev, value]
    );
  };

  const handleGenerate = async (e: FormEvent) => {
    e.preventDefault();
    if (selectedTypes.length === 0) {
      setBanner({ variant: "error", message: "Select at least one question type." });
      return;
    }
    setGenerating(true);
    setBanner(null);
    try {
      const result = await questionsApi.generateBank({
        concept_ids: selectedConceptId ? [selectedConceptId] : [],
        questions_per_concept: questionsPerConcept,
        question_types: selectedTypes,
        bloom_levels: [1, 2, 3, 4],
      });
      setBanner({
        variant: result.passed_count > 0 ? "success" : "info",
        message: `Generated ${result.total_generated} question(s): ${result.passed_count} passed validation, ${result.failed_count} rejected by quality/grounding checks.`,
      });
      await loadData();
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Question generation failed",
      });
    } finally {
      setGenerating(false);
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await questionsApi.remove(id);
      await loadData();
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Could not delete question",
      });
    }
  };

  const toggleReveal = (id: string) => {
    setRevealedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Validated Question Bank</h1>
        <p className="mt-1 text-sm text-slate-600">
          Generate source-grounded questions across Bloom&apos;s taxonomy. Every question is
          validated for answer-key integrity, ambiguity, duplicate similarity, and syllabus
          alignment before becoming active.
        </p>
      </div>

      {banner && <StateBanner variant={banner.variant} message={banner.message} />}

      {/* Generator Controls */}
      <form
        onSubmit={handleGenerate}
        className="bg-white rounded-xl border border-slate-200 p-6 space-y-4"
      >
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div>
            <label htmlFor="qb_concept" className="block text-xs font-medium text-slate-700">
              Target Concept (or All Concepts)
            </label>
            <select
              id="qb_concept"
              value={selectedConceptId}
              onChange={(e) => setSelectedConceptId(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
            >
              <option value="">All Extracted/Curated Concepts</option>
              {concepts.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="qb_count" className="block text-xs font-medium text-slate-700">
              Questions per Concept
            </label>
            <input
              id="qb_count"
              type="number"
              min={1}
              max={8}
              value={questionsPerConcept}
              onChange={(e) => setQuestionsPerConcept(Number(e.target.value))}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="qb_filter_type" className="block text-xs font-medium text-slate-700">
              Filter Existing Bank by Type
            </label>
            <select
              id="qb_filter_type"
              value={filterType}
              onChange={(e) => setFilterType(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
            >
              <option value="">All Question Types</option>
              {QUESTION_TYPES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div>
          <p className="text-xs font-medium text-slate-700 mb-2">Question Types to Generate</p>
          <div className="flex flex-wrap gap-2">
            {QUESTION_TYPES.map((qt) => {
              const checked = selectedTypes.includes(qt.value);
              return (
                <button
                  key={qt.value}
                  type="button"
                  onClick={() => toggleType(qt.value)}
                  className={`rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
                    checked
                      ? "border-academic-700 bg-academic-50 text-academic-700"
                      : "border-slate-300 bg-white text-slate-600 hover:bg-slate-50"
                  }`}
                >
                  {qt.label}
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
          <label className="flex items-center gap-2 text-xs text-slate-600">
            <input
              type="checkbox"
              checked={includeInactive}
              onChange={(e) => setIncludeInactive(e.target.checked)}
            />
            Show questions rejected by validation
          </label>
          <button
            type="submit"
            disabled={generating || concepts.length === 0}
            className="rounded-lg bg-academic-700 px-5 py-2 text-sm font-semibold text-white hover:bg-academic-800 disabled:opacity-50 transition"
          >
            {generating ? "Generating & Validating..." : "Generate Validated Bank"}
          </button>
        </div>
      </form>

      {/* Question List */}
      {loading ? (
        <LoadingSpinner label="Loading question bank..." />
      ) : questions.length === 0 ? (
        <div className="bg-white rounded-xl border border-slate-200 p-8 text-center text-sm text-slate-500">
          No validated questions in your bank yet. Select concepts and click &quot;Generate
          Validated Bank&quot; above (requires `LLM_API_KEY` in backend config).
        </div>
      ) : (
        <div className="space-y-4">
          {questions.map((q) => {
            const revealed = revealedIds.has(q.id);
            return (
              <div
                key={q.id}
                className="bg-white rounded-xl border border-slate-200 p-5 space-y-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="rounded bg-academic-100 px-2 py-0.5 font-semibold text-academic-700 uppercase">
                      {q.question_type.replace("_", " ")}
                    </span>
                    <span className="rounded bg-slate-100 px-2 py-0.5 font-medium text-slate-700">
                      {BLOOM_LABELS[q.bloom_level] ?? `Bloom ${q.bloom_level}`}
                    </span>
                    <span className="text-slate-500">
                      Concept: <strong>{q.concept_name ?? "Concept"}</strong> • Diff{" "}
                      {q.difficulty}/5
                    </span>
                    {q.source_page_ref && (
                      <span className="text-slate-400">({q.source_page_ref})</span>
                    )}
                  </div>

                  {q.validation && (
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                        q.validation.status === "passed"
                          ? "bg-emerald-100 text-emerald-800"
                          : "bg-rose-100 text-rose-800"
                      }`}
                    >
                      Validation: {q.validation.status}
                    </span>
                  )}
                </div>

                <p className="text-sm font-medium text-slate-900">{q.prompt_text}</p>

                {q.options_json.length > 0 && (
                  <ul className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs text-slate-700">
                    {q.options_json.map((opt, idx) => (
                      <li
                        key={idx}
                        className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2"
                      >
                        {opt}
                      </li>
                    ))}
                  </ul>
                )}

                {q.validation && q.validation.validator_notes && (
                  <p className="text-xs text-slate-500">
                    Validator: {q.validation.validator_notes} (grounded:{" "}
                    {q.validation.grounded_in_source ? "yes" : "no"}, key verified:{" "}
                    {q.validation.answer_key_verified ? "yes" : "no"}, dup sim:{" "}
                    {q.validation.duplicate_similarity})
                  </p>
                )}

                {revealed && (
                  <div className="rounded-lg border border-emerald-200 bg-emerald-50/50 p-3 text-xs space-y-1">
                    <p className="font-semibold text-emerald-900">
                      Answer Key: {String(q.correct_answer_json?.value ?? "")}
                      {q.numeric_tolerance !== null ? ` (±${q.numeric_tolerance})` : ""}
                    </p>
                    <p className="text-slate-700">Explanation: {q.explanation}</p>
                    {q.evaluation_rubric_json?.criteria &&
                      q.evaluation_rubric_json.criteria.length > 0 && (
                        <div>
                          <span className="font-semibold text-slate-700">Rubric: </span>
                          {q.evaluation_rubric_json.criteria
                            .map((c) => `${c.criterion} (${c.points} pt)`)
                            .join("; ")}
                        </div>
                      )}
                  </div>
                )}

                <div className="flex items-center gap-3 pt-1">
                  <button
                    type="button"
                    onClick={() => toggleReveal(q.id)}
                    className="text-xs font-semibold text-academic-700 hover:underline"
                  >
                    {revealed ? "Hide Answer & Rubric" : "Reveal Answer & Rubric"}
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDelete(q.id)}
                    className="text-xs font-semibold text-rose-700 hover:underline"
                  >
                    Delete
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
