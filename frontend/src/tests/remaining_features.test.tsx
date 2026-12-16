import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  authApi,
  conceptsApi,
  documentsApi,
  profileApi,
  tokenStorage,
} from "../api/client";
import { AuthProvider } from "../context/AuthContext";
import { ProfilePage } from "../pages/ProfilePage";
import { StudyMaterialsPage } from "../pages/StudyMaterialsPage";

describe("Remaining Features: Search, Topic Curation, Profile Data Clear", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("runs semantic search and topic curation in StudyMaterialsPage", async () => {
    vi.spyOn(documentsApi, "list").mockResolvedValue([
      {
        id: "doc-1",
        subject: "CS301",
        title: "Backpropagation Notes",
        doc_type: "notes",
        original_filename: "backprop.pdf",
        mime_type: "application/pdf",
        file_size_bytes: 2048,
        page_count: 2,
        ocr_used: false,
        processing_status: "completed",
        processing_error: null,
        topic_count: 1,
        concept_count: 1,
        ai_concept_status: "completed",
        created_at: "2026-12-15T10:00:00Z",
        updated_at: "2026-12-15T10:00:05Z",
      },
    ]);
    const searchSpy = vi.spyOn(documentsApi, "search").mockResolvedValue([
      {
        chunk_id: "chunk-1",
        document_id: "doc-1",
        document_title: "Backpropagation Notes",
        page_or_slide_number: 2,
        section_heading: "Vanishing Gradients",
        content: "Sigmoid saturation causes vanishing gradients in deep networks.",
        similarity: 0.91,
        search_mode: "vector",
      },
    ]);
    vi.spyOn(documentsApi, "getExtracted").mockResolvedValue({
      document: {
        id: "doc-1",
        subject: "CS301",
        title: "Backpropagation Notes",
        doc_type: "notes",
        original_filename: "backprop.pdf",
        mime_type: "application/pdf",
        file_size_bytes: 2048,
        page_count: 2,
        ocr_used: false,
        processing_status: "completed",
        processing_error: null,
        topic_count: 1,
        concept_count: 1,
        ai_concept_status: "completed",
        created_at: "2026-12-15T10:00:00Z",
        updated_at: "2026-12-15T10:00:05Z",
      },
      headings: ["Vanishing Gradients"],
      chapters: ["Lecture 2"],
      warnings: [],
      topics: [
        {
          id: "topic-1",
          name: "Backpropagation",
          subject: "CS301",
          page_start: 1,
          page_end: 2,
          review_status: "extracted",
          concept_count: 1,
        },
      ],
      concepts: [],
      relationships: [],
      chunks: [],
    });
    const verifySpy = vi.spyOn(conceptsApi, "updateTopic").mockResolvedValue({
      id: "topic-1",
      name: "Backpropagation",
      subject: "CS301",
      page_start: 1,
      page_end: 2,
      review_status: "verified",
      concept_count: 1,
    });

    render(
      <MemoryRouter>
        <StudyMaterialsPage />
      </MemoryRouter>
    );

    const searchInput = await screen.findByPlaceholderText(/vanishing gradients/i);
    fireEvent.change(searchInput, { target: { value: "vanishing sigmoid" } });
    fireEvent.click(screen.getByRole("button", { name: /Search Materials/i }));

    await waitFor(() => expect(searchSpy).toHaveBeenCalledWith("vanishing sigmoid"));
    expect(
      await screen.findByText(/Sigmoid saturation causes vanishing gradients/i)
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Inspect Topics & Concepts/i }));
    const verifyBtn = await screen.findByRole("button", { name: /^Verify$/i });
    fireEvent.click(verifyBtn);

    await waitFor(() =>
      expect(verifySpy).toHaveBeenCalledWith("topic-1", { review_status: "verified" })
    );
  });

  it("clears study data while keeping account in ProfilePage", async () => {
    tokenStorage.setTokens({
      access_token: "fake-access",
      refresh_token: "fake-refresh",
      token_type: "bearer",
      expires_in: 1800,
    });
    vi.spyOn(authApi, "me").mockResolvedValue({
      id: "user-1",
      email: "student@uni.edu",
      is_active: true,
      created_at: "2026-12-15T10:00:00Z",
    });
    vi.spyOn(profileApi, "get").mockResolvedValue({
      id: "profile-1",
      user_id: "user-1",
      email: "student@uni.edu",
      full_name: "Alice Student",
      university: "Tech University",
      degree_program: "CS",
      semester_or_year: "Junior",
      study_preferences: {},
      created_at: "2026-12-15T10:00:00Z",
      updated_at: "2026-12-15T10:00:00Z",
    });
    const deleteSpy = vi
      .spyOn(profileApi, "deleteData")
      .mockResolvedValue({ message: "All study data removed; account preserved" });
    vi.spyOn(window, "confirm").mockReturnValue(true);

    render(
      <MemoryRouter>
        <AuthProvider>
          <ProfilePage />
        </AuthProvider>
      </MemoryRouter>
    );

    const clearBtn = await screen.findByRole("button", {
      name: /Clear study data \(keep account\)/i,
    });
    fireEvent.click(clearBtn);

    await waitFor(() => expect(deleteSpy).toHaveBeenCalledWith(false));
    expect(
      await screen.findByText(/All study data removed; account preserved/i)
    ).toBeInTheDocument();
  });

  it("displays batch extraction summary and retries failed batches independently", async () => {
    vi.spyOn(documentsApi, "list").mockResolvedValue([
      {
        id: "doc-cloud",
        subject: "Cloud Computing",
        title: "CSE532P- Cloud Computing",
        doc_type: "ppt",
        original_filename: "CC_Unit 2.pptx",
        mime_type:
          "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        file_size_bytes: 3141964,
        page_count: 88,
        ocr_used: false,
        processing_status: "partial",
        processing_error: "1 of 2 extraction batch(es) failed and can be retried independently.",
        topic_count: 48,
        concept_count: 14,
        ai_concept_status: "partial",
        batch_summary: {
          total_batches: 2,
          completed_batches: 1,
          failed_batches: 1,
        },
        created_at: "2026-12-15T10:00:00Z",
        updated_at: "2026-12-15T10:05:00Z",
      },
    ]);
    const reprocessSpy = vi.spyOn(documentsApi, "reprocess").mockResolvedValue({
      id: "doc-cloud",
      subject: "Cloud Computing",
      title: "CSE532P- Cloud Computing",
      doc_type: "ppt",
      original_filename: "CC_Unit 2.pptx",
      mime_type:
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
      file_size_bytes: 3141964,
      page_count: 88,
      ocr_used: false,
      processing_status: "pending",
      processing_error: null,
      topic_count: 48,
      concept_count: 14,
      ai_concept_status: "partial",
      created_at: "2026-12-15T10:00:00Z",
      updated_at: "2026-12-15T10:06:00Z",
    });

    render(
      <MemoryRouter>
        <StudyMaterialsPage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/Batches: 1\/2 \(1 failed\)/i)).toBeInTheDocument();
    const retryBtn = screen.getByRole("button", { name: /Retry Failed Batches/i });
    fireEvent.click(retryBtn);

    await waitFor(() =>
      expect(reprocessSpy).toHaveBeenCalledWith("doc-cloud", { retryFailedOnly: true })
    );
  });
});

