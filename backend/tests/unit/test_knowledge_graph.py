import uuid

from app.models.document import Concept, ConceptRelationship, Topic
from app.services.curriculum.conflict_detector import (
    analyze_curriculum_duplicates_and_conflicts,
)
from app.services.knowledge_graph.graph_service import (
    build_layered_graph_view,
    get_concept_ancestors_and_descendants,
    validate_prerequisite_edges,
)


def _make_concept(name: str, difficulty: int = 2, doc_id: uuid.UUID | None = None, formulas: list[str] | None = None, definitions: list[str] | None = None) -> Concept:
    return Concept(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        source_document_id=doc_id or uuid.uuid4(),
        name=name,
        description=f"Explanation of {name}",
        definitions_json=definitions or [],
        formulas_json=formulas or [],
        examples_json=[],
        difficulty_level=difficulty,
        is_verified=False,
    )


def _make_edge(src: uuid.UUID, tgt: uuid.UUID, conf: float = 0.8, created_by: str = "ai") -> ConceptRelationship:
    return ConceptRelationship(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        source_concept_id=src,
        target_concept_id=tgt,
        relation_type="prerequisite",
        confidence_score=conf,
        validation_status="pending",
        created_by=created_by,
    )


def test_validate_breaks_cycles_and_rejects_self_loop() -> None:
    c_calc = _make_concept("Calculus", difficulty=1)
    c_deriv = _make_concept("Derivatives", difficulty=2)
    c_chain = _make_concept("Chain Rule", difficulty=3)

    e1 = _make_edge(c_calc.id, c_deriv.id, conf=0.95)
    e2 = _make_edge(c_deriv.id, c_chain.id, conf=0.90)
    e_cycle = _make_edge(c_chain.id, c_calc.id, conf=0.40)  # Lowest confidence cycle edge
    e_self = _make_edge(c_deriv.id, c_deriv.id, conf=0.99)

    summary = validate_prerequisite_edges([c_calc, c_deriv, c_chain], [e1, e2, e_cycle, e_self])
    assert summary.is_acyclic is True
    assert e1.validation_status == "validated"
    assert e2.validation_status == "validated"
    assert e_cycle.validation_status == "rejected"
    assert e_self.validation_status == "rejected"


def test_layered_graph_and_ancestor_chain() -> None:
    c1 = _make_concept("Calculus", difficulty=1)
    c2 = _make_concept("Derivatives", difficulty=2)
    c3 = _make_concept("Chain Rule", difficulty=3)
    c4 = _make_concept("Backpropagation", difficulty=4)

    rels = [
        _make_edge(c1.id, c2.id, conf=0.9),
        _make_edge(c2.id, c3.id, conf=0.9),
        _make_edge(c3.id, c4.id, conf=0.9),
    ]

    nodes, visible_rels, summary = build_layered_graph_view([c4, c2, c1, c3], rels)
    assert summary.is_acyclic is True
    assert len(visible_rels) == 3
    layer_by_name = {n.concept.name: n.layer for n in nodes}
    assert layer_by_name == {
        "Calculus": 0,
        "Derivatives": 1,
        "Chain Rule": 2,
        "Backpropagation": 3,
    }

    chain = get_concept_ancestors_and_descendants([c1, c2, c3, c4], rels, c4.id)
    assert [c.name for c in chain.ordered_prerequisites] == [
        "Calculus",
        "Derivatives",
        "Chain Rule",
    ]
    assert [c.name for c in chain.direct_prerequisites] == ["Chain Rule"]


def test_duplicate_and_conflict_detection() -> None:
    doc_a = uuid.uuid4()
    doc_b = uuid.uuid4()
    uid = uuid.uuid4()

    t1 = Topic(id=uuid.uuid4(), user_id=uid, document_id=doc_a, name="Gradient Descent", subject="ML")
    t2 = Topic(id=uuid.uuid4(), user_id=uid, document_id=doc_b, name="Gradient Descent", subject="ML")

    c1 = _make_concept(
        "Gradient Descent",
        doc_id=doc_a,
        formulas=["theta = theta - alpha * grad L(theta)"],
        definitions=["Iterative optimization moving opposite the gradient."],
    )
    c2 = _make_concept(
        "Gradient Descent",
        doc_id=doc_b,
        formulas=["theta = theta + alpha * grad L(theta)"],  # Conflicting sign
        definitions=["Ascent step maximizing objective."],
    )

    report = analyze_curriculum_duplicates_and_conflicts([t1, t2], [c1, c2])
    assert len(report.duplicate_topics) == 1
    assert len(report.duplicate_concepts) == 1
    assert len(report.conflicting_concepts) == 1
    assert "Different formulas" in report.conflicting_concepts[0].conflict_reason


def test_prerequisite_allows_conceptual_dependency_despite_higher_source_difficulty() -> None:
    c_model = _make_concept("Machine Reference Model", difficulty=3)
    c_model.description = "Virtualization machine reference model defining ISA and ABI interfaces."
    c_api = _make_concept("Application Programming Interface (API)", difficulty=1)
    c_api.description = "Interface exposed according to the virtualization machine reference model."
    c_other = _make_concept("Unrelated Billing Tier", difficulty=4)
    c_basic = _make_concept("Basic Tag", difficulty=1)

    strong_edge = _make_edge(c_model.id, c_api.id, conf=0.80)
    questionable_edge = _make_edge(c_other.id, c_basic.id, conf=0.55)
    missing_edge = _make_edge(uuid.uuid4(), c_api.id, conf=0.90)

    summary = validate_prerequisite_edges(
        [c_model, c_api, c_other, c_basic],
        [strong_edge, questionable_edge, missing_edge],
    )
    assert summary.is_acyclic is True
    assert strong_edge.validation_status == "validated"
    assert "allowed for foundational models/architectures" in (strong_edge.validation_reason or "")
    assert questionable_edge.validation_status == "pending"
    assert "Questionable dependency flagged for review" in (questionable_edge.validation_reason or "")
    assert missing_edge.validation_status == "rejected"
    assert "Missing prerequisite" in (missing_edge.validation_reason or "")

