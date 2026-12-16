# AI-Powered University Study Gap Analyzer (StudyGap AI)

An evidence-based full-stack academic diagnostic platform that analyzes student-provided study materials, builds NetworkX prerequisite concept knowledge graphs, generates and validates multi-format questions, runs adaptive diagnostic assessments, traces concept mastery with rule-based scoring and Bayesian Knowledge Tracing (BKT), performs multi-observation root-cause analysis, and produces a prerequisite-first personalized learning roadmap.

## Key Capabilities (Phases 1–8 Complete)

1. **Secure Student Accounts & Data Isolation**: Argon2id password hashing, JWT access/refresh rotation, `jti` logout revocation, expiring single-use reset tokens, rate limiting, and strict per-student `user_id` isolation.
2. **Document Upload, Extraction & OCR**: Upload PDFs (`PyMuPDF`), PowerPoint decks (`python-pptx`), and syllabi (`.txt`/`.md`) with magic-byte/OOXML validation, private storage, layout heading/chapter parsing, and `Tesseract OCR` fallback for scanned pages.
3. **Concept Curation, Conflict Detection & Knowledge Graph**: Grounded LLM concept extraction, student edit/verify/merge/delete workbench, `scikit-learn` TF-IDF duplicate & conflict detection, and `NetworkX` DAG validation (cycle breaking, topological layering, ancestor chain traversal).
4. **Hybrid Question Bank & Validation Gate**: Supports MCQs, True/False, Fill-in-the-blank, Short/Long Descriptive, Numerical, Application, and Problem-Solving across Bloom's taxonomy (1–6), validated for answer keys, ambiguity, source grounding, and duplicate similarity before activation.
5. **Adaptive Assessment & Evaluation Engine**: Difficulty stepping and prerequisite drill-down with deterministic checking, numerical tolerance checking, isolated Docker Python sandbox (`docker/sandbox/Dockerfile`), and structured LLM rubric evaluation.
6. **Mastery (Rule-Based + BKT) & Root-Cause Analysis**: Transparent rule-based mastery + per-concept BKT (`P(L0), P(T), P(G), P(S)`), immutable mastery history, misconception tracking, and multi-observation confirmation separating confirmed gaps from hypotheses.
7. **Personalized Learning Roadmap & Analytics Dashboard**: Topological prerequisite-first study sequence, estimated study times, suggested practice questions, spaced reassessment schedules, and Recharts mastery analytics.
8. **Hardening & Deployment**: Security headers, real-curriculum evaluation tests, Postman collection, Dockerfiles, Vercel, and Render manifests.

## Local Development & Verification

### Backend
```powershell
cd backend
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\uvicorn.exe app.main:app --reload
```

### Frontend
```powershell
cd frontend
npm install
npm test
npm run build
npm run dev
```

## Documentation
- [Architecture & API Reference](docs/architecture.md)
- [Deployment & Backup Guide](docs/deployment.md)
- [Diagnostic Evaluation Report](docs/evaluation.md)
- [Postman Collection](docs/postman_collection.json)
