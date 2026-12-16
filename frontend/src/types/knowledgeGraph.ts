import type { LearningObjective } from "./documents";

export interface ConceptDetail {
  id: string;
  topic_id: string | null;
  topic_name: string | null;
  source_document_id: string;
  source_document_title: string | null;
  subject: string | null;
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
  learning_objectives: LearningObjective[];
}

export interface ConceptCreatePayload {
  source_document_id: string;
  topic_id?: string | null;
  subject?: string | null;
  name: string;
  subtopic?: string | null;
  description: string;
  definitions_json?: string[];
  formulas_json?: string[];
  difficulty_level?: number;
  source_page_ref?: string | null;
  learning_objectives?: string[];
}

export interface ConceptUpdatePayload {
  name?: string;
  subject?: string | null;
  subtopic?: string | null;
  description?: string;
  definitions_json?: string[];
  formulas_json?: string[];
  difficulty_level?: number;
  source_page_ref?: string | null;
  is_verified?: boolean;
}

export interface CurriculumAnalysis {
  duplicate_topics: {
    topic_a_id: string;
    topic_a_name: string;
    topic_a_document_id: string;
    topic_b_id: string;
    topic_b_name: string;
    topic_b_document_id: string;
    similarity: number;
  }[];
  duplicate_concepts: {
    concept_a_id: string;
    concept_a_name: string;
    concept_a_document_id: string;
    concept_b_id: string;
    concept_b_name: string;
    concept_b_document_id: string;
    similarity: number;
  }[];
  conflicting_concepts: {
    concept_a_id: string;
    concept_a_name: string;
    concept_a_document_id: string;
    concept_a_summary: string;
    concept_b_id: string;
    concept_b_name: string;
    concept_b_document_id: string;
    concept_b_summary: string;
    conflict_reason: string;
  }[];
}

export interface GraphNode {
  id: string;
  name: string;
  subject: string | null;
  topic_name: string | null;
  subtopic: string | null;
  description: string;
  difficulty_level: number;
  source_page_ref: string | null;
  is_verified: boolean;
  layer: number;
  order_in_layer: number;
  prerequisite_count: number;
  dependent_count: number;
}

export interface GraphEdge {
  id: string;
  source_concept_id: string;
  source_concept_name: string;
  target_concept_id: string;
  target_concept_name: string;
  relation_type: "prerequisite" | "related" | string;
  confidence_score: number;
  validation_status: "validated" | "pending" | "rejected" | string;
  validation_reason: string | null;
  created_by: string;
}

export interface GraphValidationSummary {
  is_acyclic: boolean;
  validated_count: number;
  pending_count: number;
  rejected_count: number;
  warnings: string[];
  topological_order: string[];
}

export interface KnowledgeGraphData {
  subjects: string[];
  nodes: GraphNode[];
  edges: GraphEdge[];
  validation: GraphValidationSummary;
}

export interface ConceptAncestors {
  concept_id: string;
  concept_name: string;
  ordered_prerequisites: ConceptDetail[];
  direct_prerequisites: ConceptDetail[];
  dependents: ConceptDetail[];
}
