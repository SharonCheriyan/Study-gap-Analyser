import { ChangeEvent, DragEvent, FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ApiError, conceptsApi, documentsApi } from "../api/client";
import { LoadingSpinner, StateBanner } from "../components/StateBanner";
import type {
  DocumentExtractedContent,
  DocumentSearchHit,
  DocumentSummary,
} from "../types/documents";

const ALLOWED_EXTENSIONS = [".pdf", ".pptx", ".txt", ".md"];
const MAX_SIZE_MB = 25;

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleString();
}

function getExtension(filename: string): string {
  const dot = filename.lastIndexOf(".");
  return dot === -1 ? "" : filename.slice(dot).toLowerCase();
}

function statusBadgeClass(status: string): string {
  switch (status) {
    case "completed":
      return "bg-emerald-100 text-emerald-800 border-emerald-200";
    case "partial":
      return "bg-amber-100 text-amber-800 border-amber-200";
    case "processing":
    case "pending":
      return "bg-blue-100 text-blue-800 border-blue-200";
    case "failed":
      return "bg-rose-100 text-rose-800 border-rose-200";
    default:
      return "bg-slate-100 text-slate-700 border-slate-200";
  }
}

const BLOOM_LABELS: Record<number, string> = {
  1: "Remember",
  2: "Understand",
  3: "Apply",
  4: "Analyze",
  5: "Evaluate",
  6: "Create",
};

export function StudyMaterialsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [loadingList, setLoadingList] = useState(true);
  const [listError, setListError] = useState<string | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [subject, setSubject] = useState("");
  const [docType, setDocType] = useState("notes");
  const [dragActive, setDragActive] = useState(false);

  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [banner, setBanner] = useState<{ variant: "success" | "error" | "info"; message: string } | null>(
    null
  );

  const [selectedDocId, setSelectedDocId] = useState<string | null>(
    searchParams.get("doc")
  );
  const [extracted, setExtracted] = useState<DocumentExtractedContent | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [activeTab, setActiveTab] = useState<"topics" | "concepts" | "chunks">("topics");

  const [searchQuery, setSearchQuery] = useState("");
  const [searchHits, setSearchHits] = useState<DocumentSearchHit[]>([]);
  const [searching, setSearching] = useState(false);
  const [hasSearched, setHasSearched] = useState(false);

  const loadDocuments = useCallback(async () => {
    try {
      const items = await documentsApi.list();
      setDocuments(items);
      setListError(null);
    } catch (err) {
      setListError(err instanceof ApiError ? err.message : "Failed to load uploaded documents");
    } finally {
      setLoadingList(false);
    }
  }, []);

  const loadExtracted = useCallback(async (docId: string) => {
    setLoadingDetail(true);
    try {
      const data = await documentsApi.getExtracted(docId);
      setExtracted(data);
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Could not load extracted content",
      });
    } finally {
      setLoadingDetail(false);
    }
  }, []);

  useEffect(() => {
    loadDocuments();
  }, [loadDocuments]);

  useEffect(() => {
    if (selectedDocId) {
      loadExtracted(selectedDocId);
    } else {
      setExtracted(null);
    }
  }, [selectedDocId, loadExtracted]);

  // Poll documents that are pending or processing
  useEffect(() => {
    const activeIds = documents
      .filter((d) => d.processing_status === "pending" || d.processing_status === "processing")
      .map((d) => d.id);
    if (activeIds.length === 0) return;

    const timer = window.setInterval(async () => {
      await loadDocuments();
      if (selectedDocId && activeIds.includes(selectedDocId)) {
        await loadExtracted(selectedDocId);
      }
    }, 1500);

    return () => window.clearInterval(timer);
  }, [documents, selectedDocId, loadDocuments, loadExtracted]);

  const validateAndSelectFile = (file: File | null) => {
    setBanner(null);
    if (!file) {
      setSelectedFile(null);
      return;
    }
    const ext = getExtension(file.name);
    if (!ALLOWED_EXTENSIONS.includes(ext)) {
      setSelectedFile(null);
      setBanner({
        variant: "error",
        message: `Unsupported file format "${ext || "unknown"}". Please choose a PDF, PPTX, TXT, or MD syllabus file.`,
      });
      return;
    }
    if (file.size === 0) {
      setSelectedFile(null);
      setBanner({ variant: "error", message: "The selected file is empty (0 bytes)." });
      return;
    }
    if (file.size > MAX_SIZE_MB * 1024 * 1024) {
      setSelectedFile(null);
      setBanner({
        variant: "error",
        message: `File exceeds the ${MAX_SIZE_MB} MB upload limit.`,
      });
      return;
    }
    setSelectedFile(file);
    if (ext === ".pptx") setDocType("ppt");
    else if (ext === ".txt" || ext === ".md") setDocType("syllabus");
    else setDocType("notes");
  };

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    validateAndSelectFile(e.target.files?.[0] ?? null);
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragActive(false);
    validateAndSelectFile(e.dataTransfer.files?.[0] ?? null);
  };

  const handleUpload = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedFile) {
      setBanner({ variant: "error", message: "Select a PDF, PPTX, or syllabus file first." });
      return;
    }
    setUploading(true);
    setUploadProgress(0);
    setBanner(null);
    try {
      const created = await documentsApi.upload(selectedFile, {
        subject,
        docType,
        onProgress: (pct) => setUploadProgress(pct),
      });
      setSelectedFile(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
      setBanner({
        variant: "info",
        message:
          created.duplicate_detected && created.duplicate_message
            ? created.duplicate_message
            : `"${created.original_filename}" uploaded and queued for extraction.`,
      });
      await loadDocuments();
      setSelectedDocId(created.id);
      setSearchParams({ doc: created.id });
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Upload failed",
      });
    } finally {
      setUploading(false);
    }
  };

  const handleInspect = (docId: string) => {
    setSelectedDocId(docId);
    setSearchParams({ doc: docId });
  };

  const handleDelete = async (doc: DocumentSummary) => {
    if (!window.confirm(`Remove "${doc.original_filename}" and all extracted topics/concepts?`)) {
      return;
    }
    try {
      await documentsApi.remove(doc.id);
      setBanner({
        variant: "success",
        message: `"${doc.original_filename}" deleted successfully.`,
      });
      if (selectedDocId === doc.id) {
        setSelectedDocId(null);
        setSearchParams({});
      }
      await loadDocuments();
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Failed to delete document",
      });
    }
  };

  const handleReprocess = async (docId: string) => {
    try {
      await documentsApi.reprocess(docId);
      setBanner({ variant: "info", message: "Document queued for reprocessing." });
      await loadDocuments();
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Failed to reprocess document",
      });
    }
  };

  const handleRetryFailedBatches = async (docId: string) => {
    try {
      await documentsApi.reprocess(docId, { retryFailedOnly: true });
      setBanner({
        variant: "info",
        message: "Failed extraction batches queued for independent retry.",
      });
      await loadDocuments();
      if (selectedDocId === docId) {
        await loadExtracted(docId);
      }
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Failed to retry batches",
      });
    }
  };

  const handleSearch = async (e: FormEvent) => {
    e.preventDefault();
    const cleaned = searchQuery.trim();
    if (cleaned.length < 2) {
      setBanner({ variant: "error", message: "Enter at least 2 characters to search materials." });
      return;
    }
    setSearching(true);
    setBanner(null);
    try {
      const hits = await documentsApi.search(cleaned);
      setSearchHits(hits);
      setHasSearched(true);
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Semantic search failed",
      });
    } finally {
      setSearching(false);
    }
  };

  const handleVerifyTopic = async (topicId: string, nextStatus: "verified" | "extracted") => {
    try {
      await conceptsApi.updateTopic(topicId, { review_status: nextStatus });
      if (selectedDocId) await loadExtracted(selectedDocId);
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Failed to update topic",
      });
    }
  };

  const handleDeleteTopic = async (topicId: string, topicName: string) => {
    if (!window.confirm(`Remove topic "${topicName}"? Linked concepts will be preserved.`)) {
      return;
    }
    try {
      await conceptsApi.deleteTopic(topicId);
      if (selectedDocId) await loadExtracted(selectedDocId);
      await loadDocuments();
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Failed to remove topic",
      });
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Study Materials & Extraction</h1>
        <p className="mt-1 text-sm text-slate-600">
          Upload your lecture PDFs, PowerPoint presentations, or syllabus documents. Text, headings,
          topics, and grounded concepts are extracted with source page references.
        </p>
      </div>

      {banner && <StateBanner variant={banner.variant} message={banner.message} />}
      {listError && <StateBanner variant="error" message={listError} />}

      {/* Upload Card */}
      <form
        onSubmit={handleUpload}
        className="bg-white rounded-xl border border-slate-200 p-6 space-y-4"
      >
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={handleDrop}
          className={`rounded-xl border-2 border-dashed p-6 text-center transition ${
            dragActive
              ? "border-academic-600 bg-academic-50"
              : "border-slate-300 bg-slate-50/60"
          }`}
        >
          <p className="text-sm font-semibold text-slate-800">
            Drag and drop a PDF, PPTX, or Syllabus (.txt/.md) file here
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Supported formats: PDF, PPTX, TXT, MD — Maximum size {MAX_SIZE_MB} MB
          </p>
          <div className="mt-4">
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.pptx,.txt,.md"
              onChange={handleFileChange}
              className="hidden"
              id="study-file-input"
            />
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="rounded-lg border border-academic-700 bg-white px-4 py-2 text-sm font-semibold text-academic-700 hover:bg-academic-50 transition"
            >
              Browse files
            </button>
          </div>

          {selectedFile && (
            <div className="mt-4 inline-flex items-center gap-3 rounded-lg border border-slate-200 bg-white px-4 py-2 text-left">
              <div>
                <p className="text-sm font-medium text-slate-900">{selectedFile.name}</p>
                <p className="text-xs text-slate-500">{formatBytes(selectedFile.size)}</p>
              </div>
              <button
                type="button"
                onClick={() => {
                  setSelectedFile(null);
                  if (fileInputRef.current) fileInputRef.current.value = "";
                }}
                className="text-xs font-semibold text-rose-600 hover:underline"
              >
                Clear
              </button>
            </div>
          )}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label htmlFor="doc_subject" className="block text-sm font-medium text-slate-700">
              Subject / Course (Optional)
            </label>
            <input
              id="doc_subject"
              type="text"
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              placeholder="e.g., CS229 Machine Learning"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="doc_type" className="block text-sm font-medium text-slate-700">
              Material Type
            </label>
            <select
              id="doc_type"
              value={docType}
              onChange={(e) => setDocType(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm bg-white"
            >
              <option value="notes">Lecture Notes (PDF)</option>
              <option value="ppt">Presentation Slides (PPTX)</option>
              <option value="syllabus">Course Syllabus</option>
              <option value="study_material">Study Material / Textbook Excerpt</option>
              <option value="past_paper">Previous Question Paper</option>
            </select>
          </div>
        </div>

        {uploading && (
          <div className="space-y-1.5">
            <div className="flex justify-between text-xs font-medium text-slate-600">
              <span>Uploading file...</span>
              <span>{uploadProgress}%</span>
            </div>
            <div className="h-2 w-full rounded-full bg-slate-200 overflow-hidden">
              <div
                className="h-full bg-academic-600 transition-all"
                style={{ width: `${uploadProgress}%` }}
              />
            </div>
          </div>
        )}

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={uploading || !selectedFile}
            className="rounded-lg bg-academic-700 px-5 py-2.5 text-sm font-semibold text-white hover:bg-academic-800 disabled:opacity-50 transition"
          >
            {uploading ? "Uploading..." : "Upload & Analyze Material"}
          </button>
        </div>
      </form>

      {/* Semantic Material Search */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Search Study Materials</h2>
            <p className="text-xs text-slate-500">
              Find concepts, formulas, and explanations across all uploaded PDFs, slides, and syllabi.
            </p>
          </div>
          {hasSearched && (
            <button
              type="button"
              onClick={() => {
                setSearchQuery("");
                setSearchHits([]);
                setHasSearched(false);
              }}
              className="text-xs font-semibold text-slate-600 hover:text-slate-900 self-start sm:self-auto"
            >
              Clear Search
            </button>
          )}
        </div>
        <form onSubmit={handleSearch} className="flex flex-col sm:flex-row gap-2">
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="e.g. vanishing gradients, chain rule, eigen decomposition..."
            className="flex-1 rounded-lg border border-slate-300 px-3.5 py-2 text-sm focus:border-academic-600 focus:outline-none"
          />
          <button
            type="submit"
            disabled={searching}
            className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-semibold text-white hover:bg-slate-800 disabled:opacity-50 transition"
          >
            {searching ? "Searching..." : "Search Materials"}
          </button>
        </form>

        {hasSearched && (
          <div className="space-y-2">
            {searchHits.length === 0 ? (
              <p className="text-xs text-slate-500">
                No matching excerpts found in your uploaded materials.
              </p>
            ) : (
              <div className="space-y-2">
                {searchHits.map((hit) => (
                  <div
                    key={hit.chunk_id}
                    className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-1"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => handleInspect(hit.document_id)}
                        className="text-xs font-semibold text-academic-700 hover:underline text-left"
                      >
                        {hit.document_title} • Page/Slide {hit.page_or_slide_number}
                        {hit.section_heading ? ` (${hit.section_heading})` : ""}
                      </button>
                      <span className="rounded bg-white border border-slate-200 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                        Match {Math.round(hit.similarity * 100)}% • {hit.search_mode}
                      </span>
                    </div>
                    <p className="text-xs text-slate-700 line-clamp-3">{hit.content}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Uploaded Documents List */}
      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-200 flex items-center justify-between">
          <h2 className="text-base font-semibold text-slate-900">
            Uploaded Documents ({documents.length})
          </h2>
        </div>

        {loadingList ? (
          <LoadingSpinner label="Loading uploaded documents..." />
        ) : documents.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">
            No study materials uploaded yet. Upload a PDF, PPTX, or syllabus above to begin.
          </div>
        ) : (
          <div className="divide-y divide-slate-200">
            {documents.map((doc) => (
              <div
                key={doc.id}
                className={`p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4 ${
                  selectedDocId === doc.id ? "bg-academic-50/50" : ""
                }`}
              >
                <div className="space-y-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => handleInspect(doc.id)}
                      className="text-left text-sm font-semibold text-academic-700 hover:underline truncate"
                    >
                      {doc.title}
                    </button>
                    <span
                      className={`inline-block rounded-full border px-2.5 py-0.5 text-xs font-semibold capitalize ${statusBadgeClass(
                        doc.processing_status
                      )}`}
                    >
                      {doc.processing_status}
                    </span>
                    {doc.ocr_used && (
                      <span className="inline-block rounded-full bg-indigo-50 border border-indigo-200 px-2 py-0.5 text-xs font-medium text-indigo-700">
                        OCR Applied
                      </span>
                    )}
                    {doc.batch_summary && doc.batch_summary.total_batches > 0 && (
                      <span
                        className={`inline-block rounded-full border px-2 py-0.5 text-xs font-medium ${
                          doc.batch_summary.failed_batches > 0
                            ? "bg-amber-50 border-amber-200 text-amber-800"
                            : "bg-slate-100 border-slate-200 text-slate-700"
                        }`}
                      >
                        Batches: {doc.batch_summary.completed_batches}/{doc.batch_summary.total_batches}
                        {doc.batch_summary.failed_batches > 0
                          ? ` (${doc.batch_summary.failed_batches} failed)`
                          : ""}
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-slate-500">
                    {doc.original_filename} • {doc.doc_type.toUpperCase()} •{" "}
                    {formatBytes(doc.file_size_bytes)} • {doc.page_count} page(s)/slide(s) •{" "}
                    Uploaded {formatDate(doc.created_at)}
                    {doc.subject ? ` • Subject: ${doc.subject}` : ""}
                  </p>
                  <p className="text-xs font-medium text-slate-700">
                    Topics extracted: {doc.topic_count} • Concepts identified: {doc.concept_count}
                  </p>
                  {doc.processing_error && (
                    <p className="text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded px-2.5 py-1.5 mt-1">
                      {doc.processing_error}
                    </p>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-2 flex-shrink-0">
                  <button
                    type="button"
                    onClick={() => handleInspect(doc.id)}
                    className="rounded-lg border border-academic-700 px-3 py-1.5 text-xs font-semibold text-academic-700 hover:bg-academic-50 transition"
                  >
                    Inspect Topics & Concepts
                  </button>
                  {doc.batch_summary && doc.batch_summary.failed_batches > 0 && (
                    <button
                      type="button"
                      onClick={() => handleRetryFailedBatches(doc.id)}
                      className="rounded-lg border border-amber-400 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-900 hover:bg-amber-100 transition"
                    >
                      Retry Failed Batches
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => handleReprocess(doc.id)}
                    className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 transition"
                  >
                    Reprocess
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDelete(doc)}
                    className="rounded-lg border border-rose-200 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-50 transition"
                  >
                    Remove
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Document Inspection Panel */}
      {selectedDocId && (
        <div className="bg-white rounded-xl border border-slate-200 p-6 space-y-5">
          {loadingDetail || !extracted ? (
            <LoadingSpinner label="Loading extracted syllabus, topics, and concepts..." />
          ) : (
            <>
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-slate-200 pb-4">
                <div>
                  <h2 className="text-lg font-bold text-slate-900">{extracted.document.title}</h2>
                  <p className="text-xs text-slate-500">
                    {extracted.document.original_filename} • {extracted.topics.length} topics •{" "}
                    {extracted.concepts.length} concepts • {extracted.chunks.length} text chunks
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setSelectedDocId(null);
                    setSearchParams({});
                  }}
                  className="text-xs font-semibold text-slate-600 hover:text-slate-900"
                >
                  Close Inspector
                </button>
              </div>

              {extracted.extraction_batches && extracted.extraction_batches.length > 0 && (
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-700">
                      Extraction Batches ({extracted.batch_summary?.completed_batches ?? 0}/
                      {extracted.extraction_batches.length} completed)
                    </span>
                    {(extracted.batch_summary?.failed_batches ?? 0) > 0 && (
                      <button
                        type="button"
                        onClick={() => handleRetryFailedBatches(extracted.document.id)}
                        className="rounded border border-amber-400 bg-amber-50 px-2.5 py-1 text-[11px] font-semibold text-amber-900 hover:bg-amber-100"
                      >
                        Retry Failed Batches
                      </button>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {extracted.extraction_batches.map((b) => (
                      <span
                        key={b.batch_index}
                        title={b.error || undefined}
                        className={`rounded px-2 py-0.5 text-[11px] font-medium border ${
                          b.status === "completed"
                            ? "bg-emerald-50 border-emerald-200 text-emerald-800"
                            : b.status === "failed"
                            ? "bg-rose-50 border-rose-200 text-rose-800"
                            : "bg-slate-100 border-slate-200 text-slate-600"
                        }`}
                      >
                        Batch {b.batch_index + 1} (p.{b.page_start}–{b.page_end}): {b.status}
                        {b.status === "completed" ? ` • ${b.concept_count}` : ""}
                      </span>
                    ))}
                  </div>
                </div>
              )}

              {extracted.warnings.length > 0 && (
                <StateBanner variant="info" message={extracted.warnings.join(" | ")} />
              )}

              <div className="flex gap-2 border-b border-slate-200 pb-2">
                <button
                  type="button"
                  onClick={() => setActiveTab("topics")}
                  className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
                    activeTab === "topics"
                      ? "bg-academic-700 text-white"
                      : "text-slate-600 hover:bg-slate-100"
                  }`}
                >
                  Topics & Structure ({extracted.topics.length})
                </button>
                <button
                  type="button"
                  onClick={() => setActiveTab("concepts")}
                  className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
                    activeTab === "concepts"
                      ? "bg-academic-700 text-white"
                      : "text-slate-600 hover:bg-slate-100"
                  }`}
                >
                  Concepts & Objectives ({extracted.concepts.length})
                </button>
                <button
                  type="button"
                  onClick={() => setActiveTab("chunks")}
                  className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
                    activeTab === "chunks"
                      ? "bg-academic-700 text-white"
                      : "text-slate-600 hover:bg-slate-100"
                  }`}
                >
                  Extracted Text ({extracted.chunks.length})
                </button>
              </div>

              {activeTab === "topics" && (
                <div className="space-y-4">
                  {extracted.chapters.length > 0 && (
                    <div>
                      <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                        Detected Chapters / Modules
                      </h3>
                      <div className="mt-2 flex flex-wrap gap-2">
                        {extracted.chapters.map((ch) => (
                          <span
                            key={ch}
                            className="rounded-md bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-800"
                          >
                            {ch}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  {extracted.topics.length === 0 ? (
                    <p className="text-sm text-slate-500">No topics extracted for this document.</p>
                  ) : (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                      {extracted.topics.map((topic) => (
                        <div
                          key={topic.id}
                          className="rounded-lg border border-slate-200 p-3.5 bg-slate-50/50 flex flex-col justify-between gap-2"
                        >
                          <div>
                            <div className="flex items-start justify-between gap-2">
                              <p className="text-sm font-semibold text-slate-900">{topic.name}</p>
                              <span
                                className={`rounded-full px-2 py-0.5 text-[11px] font-semibold capitalize ${
                                  topic.review_status === "verified"
                                    ? "bg-emerald-100 text-emerald-800"
                                    : "bg-slate-200 text-slate-700"
                                }`}
                              >
                                {topic.review_status}
                              </span>
                            </div>
                            <p className="mt-1 text-xs text-slate-500">
                              {topic.page_start
                                ? `Pages/Slides ${topic.page_start}–${topic.page_end ?? topic.page_start}`
                                : "Page range unspecified"}{" "}
                              • {topic.concept_count} concept(s)
                            </p>
                          </div>
                          <div className="flex items-center gap-2 pt-1">
                            <button
                              type="button"
                              onClick={() =>
                                handleVerifyTopic(
                                  topic.id,
                                  topic.review_status === "verified" ? "extracted" : "verified"
                                )
                              }
                              className="rounded border border-emerald-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-emerald-700 hover:bg-emerald-50"
                            >
                              {topic.review_status === "verified" ? "Unverify" : "Verify"}
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDeleteTopic(topic.id, topic.name)}
                              className="rounded border border-rose-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-50"
                            >
                              Remove
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {activeTab === "concepts" && (
                <div className="space-y-4">
                  {extracted.concepts.length === 0 ? (
                    <StateBanner
                      variant="info"
                      message={
                        extracted.document.processing_error ||
                        "No AI-extracted concepts are stored for this document yet."
                      }
                    />
                  ) : (
                    <>
                      {extracted.concepts.map((concept) => (
                        <div
                          key={concept.id}
                          className="rounded-lg border border-slate-200 p-4 space-y-2"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div>
                              <h3 className="text-sm font-bold text-slate-900">{concept.name}</h3>
                              <p className="text-xs text-slate-500">
                                {concept.topic_name ? `Topic: ${concept.topic_name}` : ""}
                                {concept.subtopic ? ` • Subtopic: ${concept.subtopic}` : ""} •
                                Difficulty {concept.difficulty_level}/5
                              </p>
                            </div>
                            {concept.source_page_ref && (
                              <span className="rounded bg-academic-100 px-2 py-0.5 text-xs font-medium text-academic-700">
                                {concept.source_page_ref}
                              </span>
                            )}
                          </div>
                          <p className="text-sm text-slate-700">{concept.description}</p>

                          {concept.definitions_json.length > 0 && (
                            <div className="text-xs text-slate-700">
                              <span className="font-semibold">Definitions:</span>{" "}
                              {concept.definitions_json.join(" | ")}
                            </div>
                          )}
                          {concept.formulas_json.length > 0 && (
                            <div className="text-xs font-mono bg-slate-50 border border-slate-200 rounded p-2 text-slate-800">
                              <span className="font-sans font-semibold">Formulas: </span>
                              {concept.formulas_json.join("; ")}
                            </div>
                          )}
                          {concept.learning_objectives.length > 0 && (
                            <div className="pt-1">
                              <p className="text-xs font-semibold text-slate-600">
                                Learning Objectives:
                              </p>
                              <ul className="mt-1 list-disc list-inside text-xs text-slate-700 space-y-0.5">
                                {concept.learning_objectives.map((obj) => (
                                  <li key={obj.id}>
                                    [{BLOOM_LABELS[obj.bloom_level] ?? `L${obj.bloom_level}`}]{" "}
                                    {obj.objective_text}
                                  </li>
                                ))}
                              </ul>
                            </div>
                          )}
                          {concept.source_excerpt && (
                            <blockquote className="border-l-2 border-slate-300 pl-3 text-xs italic text-slate-500">
                              "{concept.source_excerpt}"
                            </blockquote>
                          )}
                        </div>
                      ))}

                      {extracted.relationships.length > 0 && (
                        <div className="pt-2">
                          <h3 className="text-sm font-semibold text-slate-900">
                            Candidate Concept Relationships
                          </h3>
                          <ul className="mt-2 space-y-1 text-xs text-slate-700">
                            {extracted.relationships.map((rel) => (
                              <li key={rel.id}>
                                <span className="font-semibold">{rel.source_concept_name}</span> →{" "}
                                <span className="font-semibold">{rel.target_concept_name}</span> (
                                {rel.relation_type}, confidence{" "}
                                {Math.round(rel.confidence_score * 100)}%)
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </>
                  )}
                </div>
              )}

              {activeTab === "chunks" && (
                <div className="space-y-3 max-h-[480px] overflow-y-auto pr-1">
                  {extracted.chunks.map((chunk) => (
                    <div
                      key={chunk.id}
                      className="rounded-lg border border-slate-200 p-3 text-xs space-y-1"
                    >
                      <div className="flex items-center justify-between text-slate-500 font-medium">
                        <span>
                          Page/Slide {chunk.page_or_slide_number}
                          {chunk.section_heading ? ` — ${chunk.section_heading}` : ""}
                        </span>
                        <span className="uppercase">{chunk.content_type}</span>
                      </div>
                      <p className="text-slate-800 whitespace-pre-wrap leading-relaxed">
                        {chunk.content}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
