import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { assessmentsApi, conceptsApi } from "../api/client";
import { AuthProvider } from "../context/AuthContext";
import { AssessmentPage } from "../pages/AssessmentPage";

describe("Phase 5 Assessment Page", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("launches an adaptive assessment, renders a question, and shows structured evaluation", async () => {
    vi.spyOn(assessmentsApi, "list").mockResolvedValue([]);
    vi.spyOn(conceptsApi, "list").mockResolvedValue([]);
    vi.spyOn(assessmentsApi, "start").mockResolvedValue({
      id: "a1",
      subject: null,
      mode: "adaptive",
      status: "in_progress",
      current_difficulty: 2,
      response_count: 0,
      average_score: null,
      started_at: "2026-12-14T10:00:00Z",
      completed_at: null,
    });
    vi.spyOn(assessmentsApi, "nextQuestion").mockResolvedValue({
      has_next: true,
      adaptation_reason: "Starting diagnostic assessment across target concepts.",
      target_difficulty: 2,
      question: {
        id: "q1",
        concept_id: "c1",
        concept_name: "Chain Rule",
        subject: "Math",
        topic_name: "Calculus",
        subtopic_name: null,
        question_type: "mcq",
        bloom_level: 2,
        difficulty: 2,
        prompt_text: "Which rule differentiates composite functions?",
        options_json: ["Chain Rule", "Bayes Theorem"],
        source_page_ref: "Page 1",
      },
    });
    vi.spyOn(assessmentsApi, "submitResponse").mockResolvedValue({
      response_id: "r1",
      question_id: "q1",
      concept_id: "c1",
      concept_name: "Chain Rule",
      updated_difficulty: 3,
      evaluation: {
        id: "e1",
        response_id: "r1",
        grading_method: "deterministic",
        is_correct: true,
        score: 1.0,
        correct_criteria_json: ["Selected the verified answer key."],
        missing_criteria_json: [],
        detected_misconceptions_json: [],
        supporting_explanation: "Chain rule applies to f(g(x)).",
        confidence_level: 1.0,
        evaluated_at: "2026-12-14T10:01:00Z",
      },
    });

    render(
      <AuthProvider>
        <MemoryRouter>
          <AssessmentPage />
        </MemoryRouter>
      </AuthProvider>
    );

    fireEvent.click(await screen.findByRole("button", { name: /Begin Assessment/i }));
    expect(
      await screen.findByText(/Which rule differentiates composite functions\?/i)
    ).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText("Chain Rule"));
    fireEvent.click(screen.getByRole("button", { name: /Submit Answer/i }));

    expect(await screen.findByText(/Correct — Score: 100%/i)).toBeInTheDocument();
    expect(screen.getByText(/Selected the verified answer key\./i)).toBeInTheDocument();
  });
});
