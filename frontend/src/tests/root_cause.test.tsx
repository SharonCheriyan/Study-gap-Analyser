import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { masteryApi, rootCauseApi } from "../api/client";
import { AuthProvider } from "../context/AuthContext";
import { RootCausePage } from "../pages/RootCausePage";

describe("Phase 6 RootCausePage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("distinguishes confirmed root causes from unconfirmed hypotheses and renders mastery", async () => {
    vi.spyOn(rootCauseApi, "findings").mockResolvedValue({
      confirmed_findings: [
        {
          id: "rc-1",
          weak_concept_id: "c2",
          weak_concept_name: "Backpropagation",
          root_cause_concept_id: "c1",
          root_cause_concept_name: "Chain Rule",
          finding_status: "confirmed",
          evidence_count: 3,
          supporting_evidence_json: [
            { type: "prerequisite_failure", concept_name: "Chain Rule", detail: "Missed derivative rule" },
          ],
          confidence_level: 0.87,
          recommended_action: "Confirmed prerequisite gap: revise 'Chain Rule'.",
          updated_at: "2026-12-15T10:00:00Z",
        },
      ],
      hypotheses: [
        {
          id: "rc-2",
          weak_concept_id: "c3",
          weak_concept_name: "Neural Networks",
          root_cause_concept_id: "c4",
          root_cause_concept_name: "Matrix Multiplication",
          finding_status: "hypothesis",
          evidence_count: 1,
          supporting_evidence_json: [],
          confidence_level: 0.52,
          recommended_action: "Unconfirmed hypothesis: run a targeted diagnostic probe.",
          updated_at: "2026-12-15T10:00:00Z",
        },
      ],
      active_misconceptions: [
        {
          id: "m-1",
          concept_id: "c1",
          concept_name: "Chain Rule",
          description: "Forgot inner derivative g'(x).",
          occurrence_count: 2,
          status: "active",
          first_seen_at: "2026-12-15T09:00:00Z",
          last_seen_at: "2026-12-15T10:00:00Z",
        },
      ],
    });
    vi.spyOn(masteryApi, "list").mockResolvedValue([
      {
        id: "ms-1",
        concept_id: "c1",
        concept_name: "Chain Rule",
        subject: "Deep Learning",
        topic_name: "Calculus",
        rule_based_score: 0.25,
        bkt_p_mastery: 0.14,
        bkt_p_init: 0.25,
        bkt_p_learn: 0.15,
        bkt_p_guess: 0.2,
        bkt_p_slip: 0.09,
        total_attempts: 2,
        correct_attempts: 0,
        mastery_band: "weak",
        last_assessed_at: "2026-12-15T10:00:00Z",
      },
    ]);
    vi.spyOn(masteryApi, "history").mockResolvedValue([]);

    render(
      <AuthProvider>
        <MemoryRouter>
          <RootCausePage />
        </MemoryRouter>
      </AuthProvider>
    );

    expect(await screen.findByText(/Confirmed Root-Cause Gaps \(1\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Unconfirmed Hypotheses \(1\)/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Probe Matrix Multiplication/i })).toBeInTheDocument();
    expect(screen.getByText(/Observed 2x/i)).toBeInTheDocument();
  });
});
