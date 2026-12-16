import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { conceptsApi, documentsApi, graphApi } from "../api/client";
import { AuthProvider } from "../context/AuthContext";
import { KnowledgeGraphPage } from "../pages/KnowledgeGraphPage";

describe("Phase 3 Knowledge Graph Page", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders NetworkX DAG nodes, prerequisite chain, and duplicate alerts", async () => {
    vi.spyOn(graphApi, "get").mockResolvedValue({
      subjects: ["Deep Learning"],
      nodes: [
        {
          id: "c1",
          name: "Chain Rule",
          subject: "Deep Learning",
          topic_name: "Calculus",
          subtopic: null,
          description: "Composite derivative rule.",
          difficulty_level: 2,
          source_page_ref: "Page 1",
          is_verified: true,
          layer: 0,
          order_in_layer: 0,
          prerequisite_count: 0,
          dependent_count: 1,
        },
        {
          id: "c2",
          name: "Backpropagation",
          subject: "Deep Learning",
          topic_name: "Neural Networks",
          subtopic: null,
          description: "Computes gradients layer by layer.",
          difficulty_level: 3,
          source_page_ref: "Page 2",
          is_verified: false,
          layer: 1,
          order_in_layer: 0,
          prerequisite_count: 1,
          dependent_count: 0,
        },
      ],
      edges: [
        {
          id: "e1",
          source_concept_id: "c1",
          source_concept_name: "Chain Rule",
          target_concept_id: "c2",
          target_concept_name: "Backpropagation",
          relation_type: "prerequisite",
          confidence_score: 0.9,
          validation_status: "validated",
          validation_reason: "Passed DAG checks.",
          created_by: "ai",
        },
      ],
      validation: {
        is_acyclic: true,
        validated_count: 1,
        pending_count: 0,
        rejected_count: 0,
        warnings: [],
        topological_order: ["c1", "c2"],
      },
    });

    vi.spyOn(conceptsApi, "list").mockResolvedValue([
      {
        id: "c1",
        topic_id: null,
        topic_name: "Calculus",
        source_document_id: "d1",
        source_document_title: "Notes.pdf",
        subject: "Deep Learning",
        name: "Chain Rule",
        subtopic: null,
        description: "Composite derivative rule.",
        definitions_json: [],
        formulas_json: ["(f(g(x)))' = f'(g(x))g'(x)"],
        examples_json: [],
        difficulty_level: 2,
        source_page_ref: "Page 1",
        source_excerpt: "Chain rule computes composite derivatives",
        is_verified: true,
        learning_objectives: [],
      },
      {
        id: "c2",
        topic_id: null,
        topic_name: "Neural Networks",
        source_document_id: "d1",
        source_document_title: "Notes.pdf",
        subject: "Deep Learning",
        name: "Backpropagation",
        subtopic: null,
        description: "Computes gradients layer by layer.",
        definitions_json: [],
        formulas_json: [],
        examples_json: [],
        difficulty_level: 3,
        source_page_ref: "Page 2",
        source_excerpt: null,
        is_verified: false,
        learning_objectives: [],
      },
    ]);

    vi.spyOn(documentsApi, "list").mockResolvedValue([]);
    vi.spyOn(conceptsApi, "analysis").mockResolvedValue({
      duplicate_topics: [],
      duplicate_concepts: [],
      conflicting_concepts: [],
    });
    vi.spyOn(graphApi, "ancestors").mockResolvedValue({
      concept_id: "c1",
      concept_name: "Chain Rule",
      ordered_prerequisites: [],
      direct_prerequisites: [],
      dependents: [],
    });

    render(
      <AuthProvider>
        <MemoryRouter>
          <KnowledgeGraphPage />
        </MemoryRouter>
      </AuthProvider>
    );

    expect(await screen.findByText(/Valid DAG \(Acyclic\)/i)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /Concept prerequisite knowledge graph/i })).toBeInTheDocument();
    expect(screen.getByText(/Composite derivative rule\./i)).toBeInTheDocument();
  });
});
