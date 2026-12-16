import re
import uuid
from dataclasses import dataclass

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.models.document import Concept, Topic


@dataclass
class DuplicateTopicFinding:
    topic_a_id: uuid.UUID
    topic_a_name: str
    topic_a_document_id: uuid.UUID
    topic_b_id: uuid.UUID
    topic_b_name: str
    topic_b_document_id: uuid.UUID
    similarity: float


@dataclass
class DuplicateConceptFinding:
    concept_a_id: uuid.UUID
    concept_a_name: str
    concept_a_document_id: uuid.UUID
    concept_b_id: uuid.UUID
    concept_b_name: str
    concept_b_document_id: uuid.UUID
    similarity: float


@dataclass
class ConflictingMaterialFinding:
    concept_a_id: uuid.UUID
    concept_a_name: str
    concept_a_document_id: uuid.UUID
    concept_a_summary: str
    concept_b_id: uuid.UUID
    concept_b_name: str
    concept_b_document_id: uuid.UUID
    concept_b_summary: str
    conflict_reason: str


@dataclass
class CurriculumAnalysisReport:
    duplicate_topics: list[DuplicateTopicFinding]
    duplicate_concepts: list[DuplicateConceptFinding]
    conflicting_concepts: list[ConflictingMaterialFinding]


def _norm_text(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", text.lower())).strip()


def _tfidf_similarity_matrix(texts: list[str]) -> list[list[float]]:
    if len(texts) < 2:
        return []
    cleaned = [_norm_text(t) or "empty" for t in texts]
    vectorizer = TfidfVectorizer(ngram_range=(1, 2), min_df=1)
    matrix = vectorizer.fit_transform(cleaned)
    return cosine_similarity(matrix).tolist()


def _formula_signature(formulas: list[str]) -> set[str]:
    return {re.sub(r"\s+", "", f.lower()) for f in formulas if f.strip()}


def analyze_curriculum_duplicates_and_conflicts(
    topics: list[Topic],
    concepts: list[Concept],
) -> CurriculumAnalysisReport:
    """Detect duplicate topics/concepts and conflicting definitions/formulas via TF-IDF similarity."""
    duplicate_topics: list[DuplicateTopicFinding] = []
    if len(topics) >= 2:
        topic_texts = [f"{t.name} {t.subject or ''}" for t in topics]
        sim_matrix = _tfidf_similarity_matrix(topic_texts)
        for i in range(len(topics)):
            for j in range(i + 1, len(topics)):
                t_a, t_b = topics[i], topics[j]
                exact = _norm_text(t_a.name) == _norm_text(t_b.name)
                sim = 1.0 if exact else float(sim_matrix[i][j])
                if sim >= 0.78:
                    duplicate_topics.append(
                        DuplicateTopicFinding(
                            topic_a_id=t_a.id,
                            topic_a_name=t_a.name,
                            topic_a_document_id=t_a.document_id,
                            topic_b_id=t_b.id,
                            topic_b_name=t_b.name,
                            topic_b_document_id=t_b.document_id,
                            similarity=round(min(1.0, sim), 3),
                        )
                    )

    duplicate_concepts: list[DuplicateConceptFinding] = []
    conflicting_concepts: list[ConflictingMaterialFinding] = []

    if len(concepts) >= 2:
        name_texts = [c.name for c in concepts]
        name_sim = _tfidf_similarity_matrix(name_texts)

        desc_texts = [
            f"{c.name} {c.description} {' '.join(c.definitions_json)}"
            for c in concepts
        ]
        desc_sim = _tfidf_similarity_matrix(desc_texts)

        for i in range(len(concepts)):
            for j in range(i + 1, len(concepts)):
                c_a, c_b = concepts[i], concepts[j]
                exact_name = _norm_text(c_a.name) == _norm_text(c_b.name)
                n_sim = 1.0 if exact_name else float(name_sim[i][j])
                d_sim = float(desc_sim[i][j])

                if exact_name or n_sim >= 0.80 or d_sim >= 0.82:
                    combined_sim = round(min(1.0, max(n_sim, d_sim)), 3)
                    duplicate_concepts.append(
                        DuplicateConceptFinding(
                            concept_a_id=c_a.id,
                            concept_a_name=c_a.name,
                            concept_a_document_id=c_a.source_document_id,
                            concept_b_id=c_b.id,
                            concept_b_name=c_b.name,
                            concept_b_document_id=c_b.source_document_id,
                            similarity=combined_sim,
                        )
                    )

                    # Check for conflicting definitions or formulas across documents
                    if c_a.source_document_id != c_b.source_document_id and (exact_name or n_sim >= 0.75):
                        formulas_a = _formula_signature(c_a.formulas_json)
                        formulas_b = _formula_signature(c_b.formulas_json)
                        if formulas_a and formulas_b and formulas_a.isdisjoint(formulas_b):
                            conflicting_concepts.append(
                                ConflictingMaterialFinding(
                                    concept_a_id=c_a.id,
                                    concept_a_name=c_a.name,
                                    concept_a_document_id=c_a.source_document_id,
                                    concept_a_summary="; ".join(c_a.formulas_json[:2]),
                                    concept_b_id=c_b.id,
                                    concept_b_name=c_b.name,
                                    concept_b_document_id=c_b.source_document_id,
                                    concept_b_summary="; ".join(c_b.formulas_json[:2]),
                                    conflict_reason="Different formulas reported for the same concept across documents.",
                                )
                            )
                        elif c_a.definitions_json and c_b.definitions_json:
                            def_pair = _tfidf_similarity_matrix(
                                [" ".join(c_a.definitions_json), " ".join(c_b.definitions_json)]
                            )
                            if def_pair and def_pair[0][1] < 0.25:
                                conflicting_concepts.append(
                                    ConflictingMaterialFinding(
                                        concept_a_id=c_a.id,
                                        concept_a_name=c_a.name,
                                        concept_a_document_id=c_a.source_document_id,
                                        concept_a_summary=c_a.definitions_json[0][:200],
                                        concept_b_id=c_b.id,
                                        concept_b_name=c_b.name,
                                        concept_b_document_id=c_b.source_document_id,
                                        concept_b_summary=c_b.definitions_json[0][:200],
                                        conflict_reason="Low semantic overlap between definitions across uploaded documents.",
                                    )
                                )

    return CurriculumAnalysisReport(
        duplicate_topics=duplicate_topics,
        duplicate_concepts=duplicate_concepts,
        conflicting_concepts=conflicting_concepts,
    )
