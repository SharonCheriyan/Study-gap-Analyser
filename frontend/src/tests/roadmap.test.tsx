import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { roadmapApi } from "../api/client";
import { AuthProvider } from "../context/AuthContext";
import { RoadmapPage } from "../pages/RoadmapPage";

describe("Phase 7 RoadmapPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders prerequisite-ordered steps, priorities, practice questions, and reassessment action", async () => {
    vi.spyOn(roadmapApi, "get").mockResolvedValue({
      roadmap_version: 2,
      total_items: 2,
      total_estimated_minutes: 95,
      critical_count: 1,
      completed_count: 0,
      items: [
        {
          id: "r1",
          roadmap_version: 2,
          concept_id: "c1",
          concept_name: "Chain Rule",
          subject: "Deep Learning",
          topic_name: "Calculus",
          bkt_p_mastery: 0.18,
          priority_rank: 1,
          priority_level: "critical",
          is_prerequisite: true,
          reason: "Confirmed prerequisite root cause affecting Backpropagation.",
          recommended_action: "Revise Chain Rule worked examples before continuing.",
          suggested_question_ids_json: ["q1"],
          suggested_questions: [
            {
              id: "q1",
              question_type: "mcq",
              bloom_level: 2,
              difficulty: 2,
              prompt_text: "Differentiate f(g(x)) using the chain rule.",
            },
          ],
          estimated_study_minutes: 55,
          reassessment_due_at: "2026-12-16T10:00:00Z",
          status: "pending",
        },
        {
          id: "r2",
          roadmap_version: 2,
          concept_id: "c2",
          concept_name: "Backpropagation",
          subject: "Deep Learning",
          topic_name: "Neural Networks",
          bkt_p_mastery: 0.25,
          priority_rank: 2,
          priority_level: "high",
          is_prerequisite: false,
          reason: "Current BKT mastery is 25%.",
          recommended_action: "Practice layer gradient derivations.",
          suggested_question_ids_json: [],
          suggested_questions: [],
          estimated_study_minutes: 40,
          reassessment_due_at: "2026-12-17T10:00:00Z",
          status: "pending",
        },
      ],
    });

    render(
      <AuthProvider>
        <MemoryRouter>
          <RoadmapPage />
        </MemoryRouter>
      </AuthProvider>
    );

    expect(await screen.findByText("Chain Rule")).toBeInTheDocument();
    expect(screen.getByText("Foundational Prerequisite")).toBeInTheDocument();
    expect(screen.getByText(/Differentiate f\(g\(x\)\) using the chain rule\./i)).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /Start Reassessment/i })).toHaveLength(2);
  });
});
