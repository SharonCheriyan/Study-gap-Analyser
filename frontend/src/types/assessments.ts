export interface AssessmentSummary {
  id: string;
  subject: string | null;
  mode: "diagnostic" | "adaptive" | "reassessment" | string;
  status: "in_progress" | "completed" | "abandoned" | string;
  current_difficulty: number;
  response_count: number;
  average_score: number | null;
  started_at: string;
  completed_at: string | null;
}

export interface AssessmentQuestionDelivery {
  id: string;
  concept_id: string;
  concept_name: string | null;
  subject: string | null;
  topic_name: string | null;
  subtopic_name: string | null;
  question_type: string;
  bloom_level: number;
  difficulty: number;
  prompt_text: string;
  options_json: string[];
  source_page_ref: string | null;
}

export interface NextQuestionPayload {
  has_next: boolean;
  adaptation_reason: string;
  target_difficulty: number;
  question: AssessmentQuestionDelivery | null;
}

export interface EvaluationResult {
  id: string;
  response_id: string;
  grading_method: string;
  is_correct: boolean;
  score: number;
  correct_criteria_json: string[];
  missing_criteria_json: string[];
  detected_misconceptions_json: string[];
  supporting_explanation: string;
  confidence_level: number;
  evaluated_at: string;
}

export interface SubmitResponseResult {
  response_id: string;
  question_id: string;
  concept_id: string;
  concept_name: string | null;
  updated_difficulty: number;
  evaluation: EvaluationResult;
}

export interface AssessmentResponseDetail {
  response_id: string;
  question_id: string;
  concept_id: string;
  concept_name: string | null;
  prompt_text: string;
  question_type: string;
  bloom_level: number;
  difficulty: number;
  response_payload_json: Record<string, unknown>;
  submitted_at: string;
  evaluation: EvaluationResult | null;
}

export interface AssessmentDetail {
  assessment: AssessmentSummary;
  responses: AssessmentResponseDetail[];
}
