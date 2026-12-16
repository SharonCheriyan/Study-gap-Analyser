import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { conceptsApi, questionsApi } from "../api/client";
import { AuthProvider } from "../context/AuthContext";
import { QuestionBankPage } from "../pages/QuestionBankPage";

describe("Phase 4 Question Bank Page", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders validated questions, validation status, and reveals answer key & rubric", async () => {
    vi.spyOn(conceptsApi, "list").mockResolvedValue([
      {
        id: "c1",
        topic_id: null,
        topic_name: "Calculus",
        source_document_id: "d1",
        source_document_title: "Notes.pdf",
        subject: "Math",
        name: "Chain Rule",
        subtopic: null,
        description: "Derivative of composite functions.",
        definitions_json: [],
        formulas_json: [],
        examples_json: [],
        difficulty_level: 2,
        source_page_ref: "Page 1",
        source_excerpt: null,
        is_verified: true,
        learning_objectives: [],
      },
    ]);

    vi.spyOn(questionsApi, "list").mockResolvedValue([
      {
        id: "q1",
        concept_id: "c1",
        concept_name: "Chain Rule",
        prerequisite_concept_id: null,
        learning_objective_id: null,
        source_document_id: "d1",
        subject: "Math",
        topic_name: "Calculus",
        subtopic_name: null,
        question_type: "mcq",
        bloom_level: 2,
        difficulty: 2,
        prompt_text: "What is the derivative of f(g(x))?",
        options_json: ["f'(g(x)) * g'(x)", "f(x) + g(x)"],
        correct_answer_json: { value: "f'(g(x)) * g'(x)" },
        numeric_tolerance: null,
        explanation: "Chain rule multiplies outer and inner derivatives.",
        evaluation_rubric_json: {},
        source_page_ref: "Page 1",
        generation_mode: "bank",
        is_active: true,
        created_at: "2026-12-14T10:00:00Z",
        validation: {
          id: "v1",
          question_id: "q1",
          status: "passed",
          grounded_in_source: true,
          answer_key_verified: true,
          ambiguity_score: 0.0,
          duplicate_similarity: 0.0,
          validator_notes: "Passed checks.",
          validated_at: "2026-12-14T10:00:01Z",
        },
      },
    ]);

    render(
      <AuthProvider>
        <MemoryRouter>
          <QuestionBankPage />
        </MemoryRouter>
      </AuthProvider>
    );

    expect(await screen.findByText(/What is the derivative of f\(g\(x\)\)\?/i)).toBeInTheDocument();
    expect(screen.getByText(/Validation: passed/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Reveal Answer & Rubric/i }));
    expect(screen.getByText(/Answer Key: f'\(g\(x\)\) \* g'\(x\)/i)).toBeInTheDocument();
  });
});
