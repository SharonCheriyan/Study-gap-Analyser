# Diagnostic & Academic Material Validation Report

## 1. Automated Evaluation Scope (`tests/evaluation/test_real_curriculum_pipeline.py`)
The evaluation suite validates the full diagnostic loop on realistic university CS/ML study materials (multi-page PDF lecture notes, PPTX slides with speaker notes, and Markdown syllabus):

1. **Extraction Fidelity**: Verifies `PyMuPDF`, `python-pptx`, and Markdown syllabus extractors preserve titles, headings, chapters, formulas, speaker notes, and page/slide references.
2. **Knowledge Graph Integrity**: Verifies NetworkX builds a valid DAG (`Derivatives -> Chain Rule -> Gradient Descent -> Backpropagation`), rejects cycles, and computes exact prerequisite chains.
3. **Question Validation Gate**: Verifies answer-key checks, ambiguity rejection, source grounding, and TF-IDF duplicate detection prevent invalid items from reaching assessments.
4. **Root-Cause Multi-Observation Rule**: Verifies a single wrong answer on a prerequisite creates only a `hypothesis`, whereas corroborating failures promote it to `confirmed`.
5. **Mastery Improvement After Learning**: Verifies that following the prerequisite-first roadmap and passing reassessments measurably increases BKT and rule-based mastery (`bkt_after > bkt_before`) and resolves active misconceptions/findings.

## 2. Explicit Scope Boundary (Section 14)
- Automated tests validate algorithmic correctness, source grounding, and simulated student mastery trajectories using mocked/structured LLM payloads and synthetic student responses.
- **Real-world diagnostic accuracy claims** (such as BKT parameter optimality $P(L_0), P(T), P(G), P(S)$ across diverse university courses and actual student learning gains) require longitudinal evaluation against real university student interaction cohorts.
