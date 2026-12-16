export interface ConceptMastery {
  id: string;
  concept_id: string;
  concept_name: string;
  subject: string | null;
  topic_name: string | null;
  rule_based_score: number;
  bkt_p_mastery: number;
  bkt_p_init: number;
  bkt_p_learn: number;
  bkt_p_guess: number;
  bkt_p_slip: number;
  total_attempts: number;
  correct_attempts: number;
  mastery_band: "strong" | "developing" | "weak" | "unassessed" | string;
  last_assessed_at: string | null;
}

export interface MasteryHistoryPoint {
  id: string;
  assessment_id: string;
  response_id: string;
  rule_based_score: number;
  bkt_p_mastery: number;
  bkt_params_json: Record<string, number>;
  evidence_weight: number;
  recorded_at: string;
}

export interface MisconceptionItem {
  id: string;
  concept_id: string;
  concept_name: string;
  description: string;
  occurrence_count: number;
  status: string;
  first_seen_at: string;
  last_seen_at: string;
}

export interface RootCauseEvidence {
  type: string;
  concept_name: string;
  response_id?: string;
  score?: number;
  occurrence_count?: number;
  detail: string;
}

export interface RootCauseFinding {
  id: string;
  weak_concept_id: string;
  weak_concept_name: string;
  root_cause_concept_id: string;
  root_cause_concept_name: string;
  finding_status: "confirmed" | "hypothesis" | "dismissed" | string;
  evidence_count: number;
  supporting_evidence_json: RootCauseEvidence[];
  confidence_level: number;
  recommended_action: string;
  updated_at: string;
}

export interface RootCauseOverview {
  confirmed_findings: RootCauseFinding[];
  hypotheses: RootCauseFinding[];
  active_misconceptions: MisconceptionItem[];
}
