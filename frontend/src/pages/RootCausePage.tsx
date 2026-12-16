import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ApiError, masteryApi, rootCauseApi } from "../api/client";
import { LoadingSpinner, StateBanner } from "../components/StateBanner";
import type {
  ConceptMastery,
  MasteryHistoryPoint,
  RootCauseFinding,
  RootCauseOverview,
} from "../types/mastery";

function bandBadge(band: string): string {
  switch (band) {
    case "strong":
      return "bg-emerald-100 text-emerald-800 border-emerald-200";
    case "developing":
      return "bg-amber-100 text-amber-800 border-amber-200";
    case "weak":
      return "bg-rose-100 text-rose-800 border-rose-200";
    default:
      return "bg-slate-100 text-slate-700 border-slate-200";
  }
}

export function RootCausePage() {
  const navigate = useNavigate();
  const [overview, setOverview] = useState<RootCauseOverview | null>(null);
  const [masteryList, setMasteryList] = useState<ConceptMastery[]>([]);
  const [selectedConceptId, setSelectedConceptId] = useState<string | null>(null);
  const [historyPoints, setHistoryPoints] = useState<MasteryHistoryPoint[]>([]);
  const [loading, setLoading] = useState(true);
  const [analyzing, setAnalyzing] = useState(false);
  const [banner, setBanner] = useState<{ variant: "success" | "error" | "info"; message: string } | null>(
    null
  );

  const loadAll = useCallback(async () => {
    try {
      const [ov, mList] = await Promise.all([rootCauseApi.findings(), masteryApi.list()]);
      setOverview(ov);
      setMasteryList(mList);
      if (mList.length > 0 && !selectedConceptId) {
        setSelectedConceptId(mList[0].concept_id);
      }
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Failed to load diagnostic analysis",
      });
    } finally {
      setLoading(false);
    }
  }, [selectedConceptId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (!selectedConceptId) {
      setHistoryPoints([]);
      return;
    }
    masteryApi
      .history(selectedConceptId)
      .then(setHistoryPoints)
      .catch(() => setHistoryPoints([]));
  }, [selectedConceptId]);

  const handleReanalyze = async () => {
    setAnalyzing(true);
    setBanner(null);
    try {
      const ov = await rootCauseApi.analyze();
      setOverview(ov);
      setBanner({
        variant: "success",
        message: "Root-cause diagnostics refreshed using latest mastery & assessment evidence.",
      });
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Failed to refresh analysis",
      });
    } finally {
      setAnalyzing(false);
    }
  };

  const handleProbe = async (finding: RootCauseFinding) => {
    try {
      const assessment = await rootCauseApi.probe(finding.id);
      navigate(`/assessments?resume=${assessment.id}`);
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Could not launch prerequisite probe",
      });
    }
  };

  const chartData = historyPoints.map((pt, idx) => ({
    attempt: `#${idx + 1}`,
    bkt: Math.round(pt.bkt_p_mastery * 100),
    rule: Math.round(pt.rule_based_score * 100),
  }));

  if (loading) {
    return <LoadingSpinner label="Loading BKT mastery and root-cause diagnostics..." />;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">
            Root-Cause Analysis &amp; Mastery Tracing
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Confirmed prerequisite gaps require multiple corroborating observations; single-point
            inferences remain clearly labeled as unconfirmed hypotheses.
          </p>
        </div>
        <button
          type="button"
          onClick={handleReanalyze}
          disabled={analyzing}
          className="rounded-lg border border-academic-700 px-4 py-2 text-xs font-semibold text-academic-700 hover:bg-academic-50 disabled:opacity-50"
        >
          {analyzing ? "Analyzing..." : "Re-run Diagnostics"}
        </button>
      </div>

      {banner && <StateBanner variant={banner.variant} message={banner.message} />}

      {/* Confirmed Root Causes */}
      <div className="bg-white rounded-xl border border-rose-200 p-6 space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-bold text-rose-900">
            Confirmed Root-Cause Gaps ({overview?.confirmed_findings.length ?? 0})
          </h2>
          <span className="rounded-full bg-rose-100 px-2.5 py-0.5 text-xs font-semibold text-rose-800">
            Multi-Observation Verified
          </span>
        </div>

        {!overview || overview.confirmed_findings.length === 0 ? (
          <p className="text-sm text-slate-500">
            No confirmed prerequisite root causes yet. Complete assessments to gather diagnostic
            evidence across concepts and prerequisites.
          </p>
        ) : (
          <div className="space-y-3">
            {overview.confirmed_findings.map((f) => (
              <div key={f.id} className="rounded-lg border border-rose-200 bg-rose-50/40 p-4 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-sm font-bold text-slate-900">
                    Weak Concept: <span className="text-rose-800">{f.weak_concept_name}</span> ← Root
                    Cause: <span className="text-academic-700">{f.root_cause_concept_name}</span>
                  </p>
                  <span className="text-xs font-semibold text-rose-800">
                    Confidence: {Math.round(f.confidence_level * 100)}% ({f.evidence_count} evidence
                    items)
                  </span>
                </div>
                <p className="text-xs font-medium text-slate-800">{f.recommended_action}</p>
                <ul className="list-disc list-inside text-xs text-slate-600 space-y-0.5">
                  {f.supporting_evidence_json.map((ev, i) => (
                    <li key={i}>
                      [{ev.concept_name}] {ev.detail}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Unconfirmed AI / Graph Hypotheses */}
      <div className="bg-white rounded-xl border border-amber-200 p-6 space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-bold text-amber-900">
            Unconfirmed Hypotheses ({overview?.hypotheses.length ?? 0})
          </h2>
          <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-800">
            Needs Diagnostic Verification
          </span>
        </div>

        {!overview || overview.hypotheses.length === 0 ? (
          <p className="text-sm text-slate-500">No pending prerequisite hypotheses.</p>
        ) : (
          <div className="space-y-3">
            {overview.hypotheses.map((h) => (
              <div
                key={h.id}
                className="rounded-lg border border-amber-200 bg-amber-50/40 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
              >
                <div className="space-y-1">
                  <p className="text-sm font-semibold text-slate-900">
                    Struggle on {h.weak_concept_name} → Suspected prerequisite:{" "}
                    {h.root_cause_concept_name}
                  </p>
                  <p className="text-xs text-slate-700">{h.recommended_action}</p>
                  <p className="text-xs text-slate-500">
                    Confidence: {Math.round(h.confidence_level * 100)}% • {h.evidence_count}{" "}
                    supporting observation(s)
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => handleProbe(h)}
                  className="rounded-lg bg-amber-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-amber-700 flex-shrink-0"
                >
                  Probe {h.root_cause_concept_name}
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* BKT & Rule-Based Mastery Table + Trajectory Chart */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
          <h2 className="text-base font-bold text-slate-900">
            Concept Mastery Estimates (BKT + Rule-Based)
          </h2>
          {masteryList.length === 0 ? (
            <p className="text-sm text-slate-500">No concepts assessed yet.</p>
          ) : (
            <div className="divide-y divide-slate-200">
              {masteryList.map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setSelectedConceptId(m.concept_id)}
                  className={`w-full text-left py-3 px-2 rounded transition flex items-center justify-between gap-2 ${
                    selectedConceptId === m.concept_id ? "bg-academic-50" : "hover:bg-slate-50"
                  }`}
                >
                  <div>
                    <p className="text-sm font-semibold text-slate-900">{m.concept_name}</p>
                    <p className="text-xs text-slate-500">
                      BKT: {Math.round(m.bkt_p_mastery * 100)}% • Rule:{" "}
                      {Math.round(m.rule_based_score * 100)}% • {m.correct_attempts}/
                      {m.total_attempts} correct
                    </p>
                  </div>
                  <span
                    className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold capitalize ${bandBadge(
                      m.mastery_band
                    )}`}
                  >
                    {m.mastery_band}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
          <h2 className="text-base font-bold text-slate-900">Historical Mastery Trajectory</h2>
          {chartData.length === 0 ? (
            <p className="text-sm text-slate-500 py-8 text-center">
              Select an assessed concept to inspect its BKT and rule-based mastery progression over
              time.
            </p>
          ) : (
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="attempt" tick={{ fontSize: 12 }} />
                  <YAxis domain={[0, 100]} unit="%" tick={{ fontSize: 12 }} />
                  <Tooltip />
                  <Line
                    type="monotone"
                    dataKey="bkt"
                    name="BKT Mastery %"
                    stroke="#2454a4"
                    strokeWidth={2.5}
                  />
                  <Line
                    type="monotone"
                    dataKey="rule"
                    name="Rule-Based %"
                    stroke="#10b981"
                    strokeWidth={2}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>

      {/* Active Misconceptions */}
      {overview && overview.active_misconceptions.length > 0 && (
        <div className="bg-white rounded-xl border border-slate-200 p-6 space-y-3">
          <h2 className="text-base font-bold text-slate-900">Recurring Misconceptions</h2>
          <ul className="divide-y divide-slate-200 text-xs">
            {overview.active_misconceptions.map((m) => (
              <li key={m.id} className="py-2.5 flex items-center justify-between gap-2">
                <span>
                  <strong>{m.concept_name}:</strong> {m.description}
                </span>
                <span className="rounded bg-slate-100 px-2 py-0.5 font-semibold text-slate-700">
                  Observed {m.occurrence_count}x
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
