import uuid
from dataclasses import dataclass

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.document import Document, DocumentChunk
from app.services.llm.client import LLMClient, LLMNotConfiguredError, LLMRequestError


@dataclass
class SemanticSearchHit:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    page_or_slide_number: int
    section_heading: str | None
    content: str
    similarity: float
    search_mode: str  # vector | tfidf


def semantic_search_chunks(
    db: Session,
    user_id: uuid.UUID,
    query: str,
    limit: int = 8,
    llm_client: LLMClient | None = None,
) -> list[SemanticSearchHit]:
    """Search student's document chunks using pgvector/embedding similarity or TF-IDF fallback."""
    cleaned_query = query.strip()
    if not cleaned_query:
        return []

    chunks = list(
        db.scalars(
            select(DocumentChunk).where(DocumentChunk.user_id == user_id)
        )
    )
    if not chunks:
        return []

    docs = list(db.scalars(select(Document).where(Document.user_id == user_id)))
    doc_titles = {d.id: d.title for d in docs}

    client = llm_client or LLMClient()
    embedded_chunks = [c for c in chunks if c.embedding is not None and len(c.embedding) > 0]

    # Use vector similarity when embeddings are stored and query can be embedded
    if embedded_chunks and client.is_configured:
        try:
            dialect_name = db.bind.dialect.name if db.bind is not None else "sqlite"
            q_vec = client.embed_texts([cleaned_query])[0]

            if dialect_name == "postgresql":
                rows = db.execute(
                    select(
                        DocumentChunk,
                        (1 - DocumentChunk.embedding.cosine_distance(q_vec)).label("sim"),
                    )
                    .where(
                        DocumentChunk.user_id == user_id,
                        DocumentChunk.embedding.is_not(None),
                    )
                    .order_by(DocumentChunk.embedding.cosine_distance(q_vec))
                    .limit(limit)
                ).all()
                return [
                    SemanticSearchHit(
                        chunk_id=chunk.id,
                        document_id=chunk.document_id,
                        document_title=doc_titles.get(chunk.document_id, "Document"),
                        page_or_slide_number=chunk.page_or_slide_number,
                        section_heading=chunk.section_heading,
                        content=chunk.content,
                        similarity=round(max(0.0, float(sim)), 4),
                        search_mode="pgvector",
                    )
                    for chunk, sim in rows
                ]

            # Portable NumPy cosine similarity over stored embeddings (e.g. SQLite dev/tests)
            q_arr = np.asarray(q_vec, dtype=float)
            q_norm = np.linalg.norm(q_arr) or 1.0
            scored: list[tuple[float, DocumentChunk]] = []
            for ch in embedded_chunks:
                c_arr = np.asarray(ch.embedding, dtype=float)
                if c_arr.shape != q_arr.shape:
                    continue
                c_norm = np.linalg.norm(c_arr) or 1.0
                sim = float(np.dot(q_arr, c_arr) / (q_norm * c_norm))
                scored.append((sim, ch))
            scored.sort(key=lambda item: item[0], reverse=True)
            return [
                SemanticSearchHit(
                    chunk_id=ch.id,
                    document_id=ch.document_id,
                    document_title=doc_titles.get(ch.document_id, "Document"),
                    page_or_slide_number=ch.page_or_slide_number,
                    section_heading=ch.section_heading,
                    content=ch.content,
                    similarity=round(max(0.0, sim), 4),
                    search_mode="vector",
                )
                for sim, ch in scored[:limit]
            ]
        except (LLMNotConfiguredError, LLMRequestError, Exception):
            pass

    # TF-IDF lexical/semantic fallback when embeddings are unavailable
    corpus = [cleaned_query.lower()] + [c.content.lower() for c in chunks]
    try:
        vec = TfidfVectorizer(ngram_range=(1, 2), min_df=1)
        mat = vec.fit_transform(corpus)
        sims = cosine_similarity(mat[0:1], mat[1:])[0]
    except ValueError:
        return []

    ranked = sorted(
        ((float(sims[idx]), ch) for idx, ch in enumerate(chunks) if sims[idx] > 0.01),
        key=lambda item: item[0],
        reverse=True,
    )
    return [
        SemanticSearchHit(
            chunk_id=ch.id,
            document_id=ch.document_id,
            document_title=doc_titles.get(ch.document_id, "Document"),
            page_or_slide_number=ch.page_or_slide_number,
            section_heading=ch.section_heading,
            content=ch.content,
            similarity=round(sim, 4),
            search_mode="tfidf",
        )
        for sim, ch in ranked[:limit]
    ]
