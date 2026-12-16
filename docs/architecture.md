# System Architecture & Implementation Status

## Phase 1: Foundation, Authentication & Student Data Isolation
- **Configuration (`app/core/config.py`)**: Environment-driven Pydantic v2 `Settings` supporting PostgreSQL (`DATABASE_URL`), JWT signing, CORS origins, upload limits, LLM settings, OCR settings, and rate limiting.
- **Security (`app/core/security.py`)**:
  - Argon2id password hashing via `pwdlib[argon2]`.
  - Short-lived JWT access tokens + rotating refresh tokens carrying unique `jti` claims.
  - SHA-256 hashed single-use expiring password reset tokens.
- **Tenant Isolation (`app/api/deps.py`)**:
  - `get_current_principal` validates Bearer JWTs, rejects revoked `jti`s, verifies active account state, and binds all queries to `current_user.id`.

## Phase 2: Study Material Upload, Extraction & Grounded Concept Analysis
- **Database Tables (`alembic/versions/0002_phase2_documents_concepts.py`)**:
  - `documents`, `document_chunks`, `topics`, `concepts`, `learning_objectives`, `concept_relationships` (all scoped by `user_id` with cascade deletion).
- **Upload Validation & Private Storage (`app/services/documents/`)**:
  - `validator.py`: Extension allowlist (`.pdf`, `.pptx`, `.txt`, `.md`), size cap, non-emptiness, and magic-byte / OOXML ZIP signature checks.
  - `storage.py`: User-isolated filesystem storage under `STORAGE_ROOT` with randomized UUID keys and path-traversal protection.
- **Document Extraction & OCR (`app/services/documents/extractor.py`, `ocr.py`)**:
  - `PyMuPDF` (`pymupdf`) extracts PDF text, layout font-size headings, chapters, and page numbers.
  - `python-pptx` extracts slide titles, body text, tables, and speaker notes.
  - `pytesseract` + `Pillow` OCR fallback triggers on sparse/scanned PDF pages (< 30 embedded chars), reporting explicit warnings/errors if Tesseract binary is unavailable.
- **Grounded LLM Concept Extraction (`app/services/llm/client.py`, `app/services/curriculum/concept_extractor.py`)**:
  - Provider-agnostic structured JSON client (`gemini` / `openai`) with Pydantic validation and anti-hallucination textual grounding filter.
  - When `LLM_API_KEY` is unconfigured, marks document `partial` with transparent notice rather than fabricating AI concepts.
- **Phase 2 API Endpoints**:
  - `POST /api/v1/documents/upload`
  - `GET /api/v1/documents`
  - `GET /api/v1/documents/{document_id}`
  - `GET /api/v1/documents/{document_id}/extracted`
  - `POST /api/v1/documents/{document_id}/reprocess`
  - `DELETE /api/v1/documents/{document_id}`
  - `GET /api/v1/dashboard/summary`

## Phase 3: Concept Curation, Duplicate/Conflict Detection & Knowledge Graph
- **Database Migration (`alembic/versions/0003_phase3_knowledge_graph.py`)**:
  - Added `duplicate_of_topic_id` & `conflict_notes` to `topics`, and `validation_reason` & `created_by` to `concept_relationships`.
- **Duplicate & Conflict Detection (`app/services/curriculum/conflict_detector.py`)**:
  - Uses `scikit-learn` TF-IDF vectorization and cosine similarity across topics, concepts, definitions, and formulas to surface duplicates and conflicting material across documents.
- **NetworkX Knowledge Graph (`app/services/knowledge_graph/graph_service.py`)**:
  - Validates prerequisite edges as a Directed Acyclic Graph (DAG), rejecting self-loops, breaking cycles by lowest confidence, flagging difficulty mismatches, computing topological layers, and traversing ancestor prerequisite chains.
- **Phase 3 API Endpoints**:
  - `GET /api/v1/concepts`, `POST /api/v1/concepts`, `PATCH /api/v1/concepts/{id}`, `DELETE /api/v1/concepts/{id}`, `POST /api/v1/concepts/{id}/merge`, `GET /api/v1/concepts/analysis`
  - `GET /api/v1/graph`, `POST /api/v1/graph/validate`, `POST /api/v1/graph/relationships`, `PATCH /api/v1/graph/relationships/{id}`, `DELETE /api/v1/graph/relationships/{id}`, `GET /api/v1/graph/concepts/{id}/ancestors`

## Phase 4: Hybrid Question Generation & Validation
- **Database Migration (`alembic/versions/0004_phase4_questions.py`)**:
  - Added `questions` and `question_validations` tables supporting 9 question types (`mcq`, `true_false`, `fill_blank`, `short_answer`, `long_descriptive`, `numerical`, `application`, `problem_solving`, `coding`) and Bloom's taxonomy levels 1–6.
- **Validation Gate (`app/services/questions/validator.py`)**:
  - Verifies answer keys, flags ambiguous phrasing traps, validates textual alignment with uploaded source chunks (`grounded_in_source`), and rejects duplicates via `scikit-learn` TF-IDF similarity before activating questions.
- **Hybrid Generator (`app/services/questions/generator.py`)**:
  - Supports initial question bank generation (`POST /api/v1/questions/generate`) and dynamic diagnostic generation (`POST /api/v1/questions/generate-dynamic`).

## Phase 5: Adaptive Assessment & Evaluation Engine
- **Database Migration (`alembic/versions/0005_phase5_assessments.py`)**:
  - Added `assessments`, `student_responses`, and `evaluation_results` tables.
- **Graders (`app/services/assessment/graders.py`)**:
  - Deterministic checking for MCQs, True/False, and Fill-in-the-blank; numerical tolerance validation; isolated Docker sandbox (`docker/sandbox/Dockerfile`, `--network=none --read-only --cap-drop=ALL`) for coding problems; and structured LLM rubric evaluation (returning score, correct criteria, missing criteria, misconceptions, explanation, and confidence level).
- **Adaptive Selector (`app/services/assessment/adaptive_selector.py`)**:
  - Steps difficulty up/down based on evaluation results and traverses NetworkX prerequisites to probe foundational concepts when a student struggles.
- **API Endpoints**: `POST /api/v1/assessments`, `GET /api/v1/assessments`, `GET /api/v1/assessments/{id}`, `GET /api/v1/assessments/{id}/next-question`, `POST /api/v1/assessments/{id}/responses`, `POST /api/v1/assessments/{id}/complete`.

## Phase 6: Mastery Tracking (Rule-Based + BKT) & Root-Cause Analysis Engine
- **Database Migration (`alembic/versions/0006_phase6_mastery_root_cause.py`)**:
  - Added `concept_mastery_state`, append-only `concept_mastery_history`, `misconceptions`, and `root_cause_findings`.
- **Mastery & Knowledge Tracing (`app/services/mastery/estimator.py`)**:
  - Combines difficulty/Bloom/recency/consistency rule-based scoring (with single-answer shrinkage) and Bayesian Knowledge Tracing ($P(L_0), P(T), P(G), P(S)$ calibrated by question type and difficulty).
- **Root-Cause Engine (`app/services/root_cause/analyzer.py`)**:
  - Traverses NetworkX prerequisite chains, aggregates weak responses and recurring misconceptions, and enforces multi-observation confirmation before upgrading a `hypothesis` to `confirmed`.
- **API Endpoints**: `GET /api/v1/mastery`, `GET /api/v1/mastery/concepts/{id}/history`, `GET /api/v1/mastery/misconceptions`, `GET /api/v1/root-cause/findings`, `POST /api/v1/root-cause/analyze`, `POST /api/v1/root-cause/findings/{id}/probe`.

## Phase 7: Personalized Learning Roadmap & Full Analytics Dashboard
- **Database Migration (`alembic/versions/0007_phase7_roadmap.py`)**:
  - Added versioned `learning_recommendations` table with priority ranks, study time estimates, suggested question IDs, and reassessment dates.
- **Prerequisite-First Sequencer (`app/services/roadmap/generator.py`)**:
  - Uses NetworkX `topological_generations` to schedule foundational prerequisites before dependent concepts, prioritizing confirmed root causes and lowest BKT mastery, and regenerates automatically on new assessment evidence.
- **API Endpoints**: `GET /api/v1/roadmap`, `POST /api/v1/roadmap/regenerate`, `PATCH /api/v1/roadmap/items/{id}`, `POST /api/v1/roadmap/items/{id}/reassess`, plus expanded `/api/v1/dashboard/summary` (subject/topic mastery, strong/weak concepts, recent assessments, upcoming revisions, and mastery trajectory).

## Phase 8 Extensions: Vector Embeddings, Semantic Search, Topic Curation & UI Polish
- **Database Migration (`alembic/versions/0008_phase8_embeddings.py`)**:
  - Enables `pgvector` extension on PostgreSQL and adds nullable `document_chunks.embedding` (`EmbeddingVector(768)` using `pgvector.sqlalchemy.Vector` on PostgreSQL and `JSON` on SQLite).
- **Semantic Search & Embeddings (`app/services/documents/search.py`, `app/services/llm/client.py`)**:
  - Stores chunk embeddings during document ingestion when an LLM API key is configured and serves `GET /api/v1/documents/search` via `pgvector` cosine distance, NumPy cosine similarity, or `scikit-learn` TF-IDF cosine fallback.
- **Topic Curation (`app/api/v1/concepts.py`)**:
  - Added `PATCH /api/v1/concepts/topics/{topic_id}` and `DELETE /api/v1/concepts/topics/{topic_id}` with strict `user_id` ownership checks.
- **Frontend Completions**:
  - Semantic search bar and Topic Verify/Remove controls in `StudyMaterialsPage.tsx`.
  - Monospace code-editor `<textarea>` for `"coding"` questions in `AssessmentPage.tsx` and `"coding"` option in `QuestionBankPage.tsx`.
  - "Clear study data (keep account)" action in `ProfilePage.tsx` (`DELETE /api/v1/profile/data` with `delete_account=false`).
  - Route-level `React.lazy` + `Suspense` code splitting in `App.tsx`.

