export interface ExtractionBatchStatus {
  batch_index: number;
  chunk_start: number;
  chunk_end: number;
  page_start: number;
  page_end: number;
  status: string;
  concept_count: number;
  error: string | null;
}

export interface BatchSummary {
  total_batches: number;
  completed_batches: number;
  failed_batches: number;
}

export interface DocumentSummary {
  id: string;
  subject: string | null;
  title: string;
  doc_type: string;
  original_filename: string;
  mime_type: string;
  file_size_bytes: number;
  page_count: number;
  ocr_used: boolean;
  processing_status: "pending" | "processing" | "completed" | "partial" | "failed" | string;
  processing_error: string | null;
  topic_count: number;
  concept_count: number;
  ai_concept_status: string | null;
  duplicate_detected?: boolean;
  duplicate_message?: string | null;
  batch_summary?: BatchSummary | null;
  created_at: string;
  updated_at: string;
}

export interface ExtractedTopic {
  id: string;
  name: string;
  subject: string | null;
  page_start: number | null;
  page_end: number | null;
  review_status: string;
  concept_count: number;
}

export interface LearningObjective {
  id: string;
  objective_text: string;
  bloom_level: number;
  source_reference: string | null;
}

export interface ExtractedConcept {
  id: string;
  topic_id: string | null;
  topic_name: string | null;
  name: string;
  subtopic: string | null;
  description: string;
  definitions_json: string[];
  formulas_json: string[];
  examples_json: string[];
  difficulty_level: number;
  source_page_ref: string | null;
  source_excerpt: string | null;
  is_verified: boolean;
  prerequisite_concept_ids?: string[];
  learning_objectives: LearningObjective[];
}

export interface ConceptRelationship {
  id: string;
  source_concept_id: string;
  source_concept_name: string;
  target_concept_id: string;
  target_concept_name: string;
  relation_type: string;
  confidence_score: number;
  validation_status: string;
  validation_reason?: string | null;
}

export interface DocumentChunkPreview {
  id: string;
  page_or_slide_number: number;
  section_heading: string | null;
  chunk_index: number;
  content: string;
  content_type: string;
}

export interface DocumentExtractedContent {
  document: DocumentSummary;
  headings: string[];
  chapters: string[];
  warnings: string[];
  extraction_batches?: ExtractionBatchStatus[];
  batch_summary?: BatchSummary | null;
  topics: ExtractedTopic[];
  concepts: ExtractedConcept[];
  relationships: ConceptRelationship[];
  chunks: DocumentChunkPreview[];
}

export interface DashboardSummary {
  uploaded_documents_count: number;
  processed_documents_count: number;
  partial_or_failed_documents_count: number;
  extracted_topics_count: number;
  extracted_concepts_count: number;
  overall_mastery: number | null;
  confirmed_root_causes_count: number;
  recent_documents: DocumentSummary[];
  available_topics: ExtractedTopic[];
  subject_mastery?: { subject: string; average_mastery: number; concept_count: number }[];
  topic_mastery?: { topic_name: string; average_mastery: number; concept_count: number }[];
  strong_concepts?: {
    concept_id: string;
    concept_name: string;
    bkt_p_mastery: number;
    total_attempts: number;
  }[];
  weak_concepts?: {
    concept_id: string;
    concept_name: string;
    bkt_p_mastery: number;
    total_attempts: number;
  }[];
  recent_assessments?: {
    id: string;
    mode: string;
    status: string;
    response_count: number;
    average_score: number | null;
    started_at: string;
  }[];
  root_cause_highlights?: {
    id: string;
    weak_concept_name: string;
    root_cause_concept_name: string;
    finding_status: string;
    confidence_level: number;
    recommended_action: string;
  }[];
  upcoming_revisions?: {
    id: string;
    concept_name: string;
    priority_level: string;
    is_prerequisite: boolean;
    estimated_study_minutes: number;
    reassessment_due_at: string;
  }[];
  mastery_progress?: {
    recorded_at: string;
    concept_name: string;
    bkt_p_mastery: number;
  }[];
}

export interface DocumentSearchHit {
  chunk_id: string;
  document_id: string;
  document_title: string;
  page_or_slide_number: number;
  section_heading: string | null;
  content: string;
  similarity: number;
  search_mode: string;
}

