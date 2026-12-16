export interface QuestionValidation {
  id: string;
  question_id: string;
  status: "passed" | "failed" | "needs_review" | string;
  grounded_in_source: boolean;
  answer_key_verified: boolean;
  ambiguity_score: number;
  duplicate_similarity: number;
  validator_notes: string | null;
  validated_at: string;
}

export interface QuestionItem {
  id: string;
  concept_id: string;
  concept_name: string | null;
  prerequisite_concept_id: string | null;
  learning_objective_id: string | null;
  source_document_id: string;
  subject: string | null;
  topic_name: string | null;
  subtopic_name: string | null;
  question_type: string;
  bloom_level: number;
  difficulty: number;
  prompt_text: string;
  options_json: string[];
  correct_answer_json: { value?: unknown; unit?: string };
  numeric_tolerance: number | null;
  explanation: string;
  evaluation_rubric_json: { criteria?: { criterion: string; points: number }[] };
  source_page_ref: string | null;
  generation_mode: string;
  is_active: boolean;
  created_at: string;
  validation: QuestionValidation | null;
}

export interface QuestionGenerationBatch {
  total_generated: number;
  passed_count: number;
  failed_count: number;
  questions: QuestionItem[];
}
