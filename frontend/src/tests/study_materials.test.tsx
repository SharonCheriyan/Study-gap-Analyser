import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { dashboardApi, documentsApi } from "../api/client";
import { AuthProvider } from "../context/AuthContext";
import { DashboardPage } from "../pages/DashboardPage";
import { StudyMaterialsPage } from "../pages/StudyMaterialsPage";

describe("Phase 2 Study Materials and Dashboard", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders uploaded documents, status, topics, and rejects unsupported files", async () => {
    vi.spyOn(documentsApi, "list").mockResolvedValue([
      {
        id: "doc-1",
        subject: "Machine Learning",
        title: "Lecture 1: Gradient Descent",
        doc_type: "notes",
        original_filename: "ml_lecture1.pdf",
        mime_type: "application/pdf",
        file_size_bytes: 4096,
        page_count: 5,
        ocr_used: false,
        processing_status: "completed",
        processing_error: null,
        topic_count: 2,
        concept_count: 3,
        ai_concept_status: "completed",
        created_at: "2026-12-14T10:00:00Z",
        updated_at: "2026-12-14T10:00:05Z",
      },
    ]);
    vi.spyOn(documentsApi, "getExtracted").mockResolvedValue({
      document: {
        id: "doc-1",
        subject: "Machine Learning",
        title: "Lecture 1: Gradient Descent",
        doc_type: "notes",
        original_filename: "ml_lecture1.pdf",
        mime_type: "application/pdf",
        file_size_bytes: 4096,
        page_count: 5,
        ocr_used: false,
        processing_status: "completed",
        processing_error: null,
        topic_count: 2,
        concept_count: 1,
        ai_concept_status: "completed",
        created_at: "2026-12-14T10:00:00Z",
        updated_at: "2026-12-14T10:00:05Z",
      },
      headings: ["Gradient Descent"],
      chapters: ["Chapter 1"],
      warnings: [],
      topics: [
        {
          id: "topic-1",
          name: "Gradient Descent",
          subject: "Machine Learning",
          page_start: 1,
          page_end: 3,
          review_status: "extracted",
          concept_count: 1,
        },
      ],
      concepts: [
        {
          id: "c-1",
          topic_id: "topic-1",
          topic_name: "Gradient Descent",
          name: "Learning Rate",
          subtopic: "Step Size",
          description: "Controls optimization step magnitude.",
          definitions_json: ["Scalar multiplier alpha"],
          formulas_json: ["theta = theta - alpha * grad"],
          examples_json: [],
          difficulty_level: 2,
          source_page_ref: "Page 2",
          source_excerpt: "Learning rate alpha scales the gradient step.",
          is_verified: false,
          learning_objectives: [],
        },
      ],
      relationships: [],
      chunks: [],
    });

    render(
      <AuthProvider>
        <MemoryRouter>
          <StudyMaterialsPage />
        </MemoryRouter>
      </AuthProvider>
    );

    expect(await screen.findByText(/Lecture 1: Gradient Descent/i)).toBeInTheDocument();
    expect(screen.getByText(/Topics extracted: 2 • Concepts identified: 3/i)).toBeInTheDocument();

    // Reject unsupported extension on client before upload
    const fileInput = document.getElementById("study-file-input") as HTMLInputElement;
    const invalidFile = new File(["binary"], "virus.exe", { type: "application/octet-stream" });
    fireEvent.change(fileInput, { target: { files: [invalidFile] } });
    expect(await screen.findByRole("alert")).toHaveTextContent(/Unsupported file format/i);

    // Inspect document topics & concepts
    fireEvent.click(screen.getByRole("button", { name: /Inspect Topics & Concepts/i }));
    await waitFor(() => {
      expect(screen.getByText(/Pages\/Slides 1–3/i)).toBeInTheDocument();
    });
  });

  it("connects DashboardPage to live uploaded material and topic counts", async () => {
    vi.spyOn(dashboardApi, "summary").mockResolvedValue({
      uploaded_documents_count: 2,
      processed_documents_count: 2,
      partial_or_failed_documents_count: 0,
      extracted_topics_count: 6,
      extracted_concepts_count: 9,
      overall_mastery: null,
      confirmed_root_causes_count: 0,
      recent_documents: [],
      available_topics: [
        {
          id: "t-1",
          name: "Backpropagation",
          subject: "Deep Learning",
          page_start: 1,
          page_end: 4,
          review_status: "extracted",
          concept_count: 3,
        },
      ],
    });

    render(
      <AuthProvider>
        <MemoryRouter>
          <DashboardPage />
        </MemoryRouter>
      </AuthProvider>
    );

    expect(await screen.findByText(/2 processed • 6 topic\(s\) • 9 concept\(s\)/i)).toBeInTheDocument();
    expect(screen.getByText("Backpropagation")).toBeInTheDocument();
  });
});
