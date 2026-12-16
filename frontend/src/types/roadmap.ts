export interface SuggestedQuestionPreview {
  id: string;
  question_type: string;
  bloom_level: number;
  difficulty: number;
  prompt_text: string;
}

export interface RoadmapItem {
  id: string;
  roadmap_version: number;
  concept_id: string;
  concept_name: string;
  subject: string | null;
  topic_name: string | null;
  bkt_p_mastery: number | null;
  priority_rank: number;
  priority_level: "critical" | "high" | "medium" | "maintenance" | string;
  is_prerequisite: boolean;
  reason: string;
  recommended_action: string;
  suggested_question_ids_json: string[];
  suggested_questions: SuggestedQuestionPreview[];
  estimated_study_minutes: number;
  reassessment_due_at: string;
  status: "pending" | "in_progress" | "completed" | string;
}

export interface RoadmapSummary {
  roadmap_version: number;
  total_items: number;
  total_estimated_minutes: number;
  critical_count: number;
  completed_count: number;
  items: RoadmapItem[];
}
