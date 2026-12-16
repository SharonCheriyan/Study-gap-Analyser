import json
import httpx
import pytest
from pydantic import BaseModel

from app.core.config import Settings
from app.services.curriculum.concept_extractor import extract_concepts_from_chunks
from app.services.documents.extractor import ExtractedChunkData
from app.services.llm.client import LLMClient, LLMNotConfiguredError, LLMRequestError


def test_llm_client_requires_api_key() -> None:
    settings = Settings(llm_api_key="", jwt_secret_key="x" * 32)
    client = LLMClient(settings=settings)
    with pytest.raises(LLMNotConfiguredError):
        extract_concepts_from_chunks(
            document_title="Calculus",
            subject="Math",
            chunks=[
                ExtractedChunkData(
                    page_or_slide_number=1,
                    section_heading="Derivatives",
                    chunk_index=0,
                    content="The derivative of x^2 is 2x.",
                )
            ],
            llm_client=client,
        )


def test_concept_extraction_grounding_filters_hallucinations() -> None:
    fake_llm_json = {
        "concepts": [
            {
                "name": "Chain Rule",
                "topic_name": "Differential Calculus",
                "subtopic": "Composite Functions",
                "description": "Differentiation rule for composite functions.",
                "definitions": ["(f o g)'(x) = f'(g(x)) * g'(x)"],
                "formulas": ["d/dx f(g(x)) = f'(g(x)) * g'(x)"],
                "examples": ["d/dx sin(x^2) = 2x cos(x^2)"],
                "difficulty_level": 3,
                "source_page_ref": "Page 1",
                "source_excerpt": "The chain rule computes the derivative of a composite function.",
                "learning_objectives": [
                    {
                        "objective_text": "Apply the chain rule to composite functions.",
                        "bloom_level": 3,
                        "source_reference": "Page 1",
                    }
                ],
                "related_concepts": ["Backpropagation"],
            },
            {
                "name": "Backpropagation",
                "topic_name": "Differential Calculus",
                "subtopic": "Neural Networks",
                "description": "Algorithm computing weight gradients via the chain rule.",
                "definitions": [],
                "formulas": [],
                "examples": [],
                "difficulty_level": 4,
                "source_page_ref": "Page 1",
                "source_excerpt": "Backpropagation applies the chain rule to compute gradients.",
                "learning_objectives": [],
                "related_concepts": ["Chain Rule"],
            },
            {
                "name": "Quantum Chromodynamics",
                "topic_name": "Physics",
                "subtopic": "Quarks",
                "description": "Unrelated hallucinated topic.",
                "definitions": [],
                "formulas": [],
                "examples": [],
                "difficulty_level": 5,
                "source_page_ref": "Page 9",
                "source_excerpt": "Strong interaction between quarks and gluons.",
                "learning_objectives": [],
                "related_concepts": [],
            },
        ],
        "prerequisite_relationships": [
            {
                "source_concept": "Chain Rule",
                "target_concept": "Backpropagation",
                "confidence_score": 0.92,
            },
            {
                "source_concept": "Quantum Chromodynamics",
                "target_concept": "Backpropagation",
                "confidence_score": 0.5,
            },
        ],
    }

    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": f"```json\n{json.dumps(fake_llm_json)}\n```"}]
                        }
                    }
                ]
            },
        )
    )
    settings = Settings(
        llm_provider="gemini",
        llm_api_key="test-key",
        jwt_secret_key="x" * 32,
    )
    llm_client = LLMClient(settings=settings, http_client=httpx.Client(transport=transport))

    chunks = [
        ExtractedChunkData(
            page_or_slide_number=1,
            section_heading="Chain Rule",
            chunk_index=0,
            content=(
                "The chain rule computes the derivative of a composite function. "
                "Backpropagation applies the chain rule to compute gradients."
            ),
        )
    ]

    output = extract_concepts_from_chunks("Calculus Notes", "Math", chunks, llm_client)
    names = [c.name for c in output.concepts]
    assert names == ["Chain Rule", "Backpropagation"]
    assert output.rejected_ungrounded_count == 1
    assert len(output.prerequisite_relationships) == 1
    assert output.prerequisite_relationships[0].source_concept == "Chain Rule"
    assert output.prerequisite_relationships[0].target_concept == "Backpropagation"


class _TinyResp(BaseModel):
    ok: bool


def test_settings_maps_gemini_api_key_fallback() -> None:
    s = Settings(gemini_api_key="mapped-secret-key", jwt_secret_key="x" * 32)
    assert s.llm_api_key == "mapped-secret-key"


def test_gemini_client_uses_header_redacts_secrets_and_handles_errors() -> None:
    secret = "super-secret-gemini-key-123"
    settings = Settings(llm_provider="gemini", llm_api_key=secret, jwt_secret_key="x" * 32)

    seen_headers: list[dict[str, str]] = []
    seen_urls: list[str] = []

    def _401_handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        seen_headers.append(dict(request.headers))
        return httpx.Response(401, json={"error": {"message": f"Invalid key {secret}"}})

    client_401 = LLMClient(
        settings=settings, http_client=httpx.Client(transport=httpx.MockTransport(_401_handler))
    )
    with pytest.raises(LLMRequestError) as exc_401:
        client_401.generate_structured("sys", "user", _TinyResp)
    assert "Invalid or unauthorized" in str(exc_401.value)
    assert secret not in str(exc_401.value)
    assert seen_headers[0].get("x-goog-api-key") == secret
    assert secret not in seen_urls[0]

    client_429 = LLMClient(
        settings=settings,
        http_client=httpx.Client(
            transport=httpx.MockTransport(lambda req: httpx.Response(429, text="Quota exceeded"))
        ),
    )
    with pytest.raises(LLMRequestError) as exc_429:
        client_429.generate_structured("sys", "user", _TinyResp)
    assert "quota exceeded" in str(exc_429.value).lower()

    def _timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    client_timeout = LLMClient(
        settings=settings, http_client=httpx.Client(transport=httpx.MockTransport(_timeout_handler))
    )
    with pytest.raises(LLMRequestError) as exc_to:
        client_timeout.generate_structured("sys", "user", _TinyResp)
    assert "timed out" in str(exc_to.value).lower()


def test_gemini_client_falls_back_on_404_model_deprecation() -> None:
    settings = Settings(
        llm_provider="gemini",
        llm_api_key="test-key",
        llm_model="gemini-2.5-flash",
        embedding_model="text-embedding-004",
        embedding_dim=4,
        jwt_secret_key="x" * 32,
    )

    def _fallback_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "gemini-2.5-flash" in url or "text-embedding-004" in url:
            return httpx.Response(404, json={"error": {"code": 404, "message": "not found"}})
        if "batchEmbedContents" in url:
            return httpx.Response(200, json={"embeddings": [{"values": [0.1, 0.2, 0.3, 0.4]}]})
        return httpx.Response(
            200, json={"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]}
        )

    client = LLMClient(
        settings=settings,
        http_client=httpx.Client(transport=httpx.MockTransport(_fallback_handler)),
    )
    res = client.generate_structured("sys", "user", _TinyResp)
    assert res.ok is True
    vecs = client.embed_texts(["cloud computing"])
    assert vecs == [[0.1, 0.2, 0.3, 0.4]]


def test_structured_output_retries_malformed_json_and_rejects_persistent_invalid_json() -> None:
    settings = Settings(llm_provider="gemini", llm_api_key="test-key", jwt_secret_key="x" * 32)
    calls = {"count": 0}

    def _retry_handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": '{"ok": '}]}}]},
            )
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]},
        )

    client = LLMClient(
        settings=settings,
        http_client=httpx.Client(transport=httpx.MockTransport(_retry_handler)),
    )
    res = client.generate_structured("sys", "user", _TinyResp, max_retries=2)
    assert res.ok is True
    assert calls["count"] == 2

    always_bad = LLMClient(
        settings=settings,
        http_client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    200,
                    json={"candidates": [{"content": {"parts": [{"text": "not valid json {"}]}}]},
                )
            )
        ),
    )
    with pytest.raises(LLMRequestError) as exc:
        always_bad.generate_structured("sys", "user", _TinyResp, max_retries=1)
    assert "invalid structured json" in str(exc.value).lower()


def test_chunk_batching_merges_duplicates_isolates_failure_and_filters_missing_prereqs() -> None:
    from app.services.curriculum.concept_extractor import extract_concepts_in_batches

    settings = Settings(llm_provider="gemini", llm_api_key="test-key", jwt_secret_key="x" * 32)
    chunks = [
        ExtractedChunkData(
            page_or_slide_number=i + 1,
            section_heading=f"Slide {i + 1}",
            chunk_index=i,
            content=f"Virtualization hypervisor container isolation segment {i + 1} " + ("x" * 600),
        )
        for i in range(6)
    ]
    call_idx = {"n": 0}

    def _batch_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        user_text = body["contents"][0]["parts"][0]["text"]
        if "Segment Batch: 1 of" in user_text:
            payload = {
                "concepts": [
                    {
                        "name": "Hypervisor",
                        "topic_name": "Virtualization",
                        "description": "Software layer abstracting hardware.",
                        "definitions": ["VMM managing guest VMs."],
                        "formulas": [],
                        "examples": [],
                        "difficulty_level": 2,
                        "source_page_ref": "Slide 1",
                        "source_excerpt": "Virtualization hypervisor container isolation segment 1",
                        "learning_objectives": [],
                        "prerequisite_concepts": ["NonExistentConcept"],
                        "related_concepts": [],
                    }
                ],
                "prerequisite_relationships": [],
            }
            return httpx.Response(
                200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]}
            )
        if "Segment Batch: 2 of" in user_text:
            # Persistent invalid JSON across corrective retries in batch 2 -> should not lose batch 1 or batch 3
            return httpx.Response(
                200, json={"candidates": [{"content": {"parts": [{"text": "{bad"}]}}]}
            )
        payload = {
            "concepts": [
                {
                    "name": "Hypervisor",
                    "topic_name": "Virtualization",
                    "description": "Software layer abstracting physical compute and memory hardware.",
                    "definitions": ["Type 1 bare-metal hypervisor."],
                    "formulas": [],
                    "examples": [],
                    "difficulty_level": 2,
                    "source_page_ref": "Slide 5",
                    "source_excerpt": "Virtualization hypervisor container isolation segment 5",
                    "learning_objectives": [],
                    "prerequisite_concepts": [],
                    "related_concepts": [],
                },
                {
                    "name": "Isolation",
                    "topic_name": "Virtualization",
                    "description": "Separating guest VM workloads safely.",
                    "definitions": [],
                    "formulas": [],
                    "examples": [],
                    "difficulty_level": 3,
                    "source_page_ref": "Slide 6",
                    "source_excerpt": "Virtualization hypervisor container isolation segment 6",
                    "learning_objectives": [],
                    "prerequisite_concepts": ["Hypervisor"],
                    "related_concepts": [],
                },
            ],
            "prerequisite_relationships": [],
        }
        return httpx.Response(
            200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]}
        )

    client = LLMClient(
        settings=settings,
        http_client=httpx.Client(transport=httpx.MockTransport(_batch_handler)),
    )
    output = extract_concepts_in_batches(
        document_title="Cloud Deck",
        subject="Cloud",
        chunks=chunks,
        llm_client=client,
        max_chars_per_batch=1500,
        max_chunks_per_batch=2,
    )
    assert [c.name for c in output.concepts] == ["Hypervisor", "Isolation"]
    assert "Slide 1" in output.concepts[0].source_page_ref
    assert "Slide 5" in output.concepts[0].source_page_ref
    assert len(output.concepts[0].definitions) == 2
    assert "NonExistentConcept" in output.unresolved_prerequisites
    assert len(output.prerequisite_relationships) == 1
    assert output.prerequisite_relationships[0].source_concept == "Hypervisor"
    assert [b.status for b in output.batch_statuses] == ["completed", "failed", "completed"]


