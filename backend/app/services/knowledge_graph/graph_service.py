import re
import uuid
from dataclasses import dataclass, field

import networkx as nx

from app.models.document import Concept, ConceptRelationship


def _conceptual_tokens(concept: Concept) -> set[str]:
    blob = " ".join(
        [
            concept.name or "",
            concept.subtopic or "",
            concept.description or "",
            " ".join(concept.definitions_json or []),
            " ".join(concept.formulas_json or []),
        ]
    )
    return {t for t in re.findall(r"[a-z0-9]{4,}", blob.lower())}


def _has_conceptual_dependency(src: Concept, tgt: Concept) -> bool:
    """Check shared vocabulary or explicit mention linking source prerequisite to target concept."""
    src_name_tokens = {t for t in re.findall(r"[a-z0-9]{3,}", (src.name or "").lower())}
    tgt_text = " ".join(
        [
            tgt.description or "",
            " ".join(tgt.definitions_json or []),
            " ".join(tgt.examples_json or []),
        ]
    ).lower()
    if src_name_tokens and any(tok in tgt_text for tok in src_name_tokens):
        return True
    src_tokens = _conceptual_tokens(src)
    tgt_tokens = _conceptual_tokens(tgt)
    return len(src_tokens & tgt_tokens) >= 2


@dataclass
class GraphValidationSummary:
    is_acyclic: bool
    validated_count: int
    pending_count: int
    rejected_count: int
    warnings: list[str] = field(default_factory=list)
    topological_order: list[uuid.UUID] = field(default_factory=list)


@dataclass
class GraphNodeData:
    concept: Concept
    layer: int
    order_in_layer: int
    prerequisite_count: int
    dependent_count: int


@dataclass
class AncestorChainResult:
    concept_id: uuid.UUID
    ordered_prerequisites: list[Concept]
    direct_prerequisites: list[Concept]
    dependents: list[Concept]


def validate_prerequisite_edges(
    concepts: list[Concept],
    relationships: list[ConceptRelationship],
) -> GraphValidationSummary:
    """Validate prerequisite edges via DAG integrity, missing-node checks, and conceptual dependency."""
    concept_map = {c.id: c for c in concepts}
    warnings: list[str] = []

    dag = nx.DiGraph()
    for c in concepts:
        dag.add_node(c.id)

    edge_lookup: dict[tuple[uuid.UUID, uuid.UUID], ConceptRelationship] = {}

    for rel in relationships:
        if rel.relation_type != "prerequisite":
            if rel.validation_status == "pending" and rel.confidence_score >= 0.5:
                rel.validation_status = "validated"
                rel.validation_reason = "Validated related concept link."
            continue

        if rel.source_concept_id == rel.target_concept_id:
            rel.validation_status = "rejected"
            rel.validation_reason = "Self-loop prerequisite relationship is invalid."
            warnings.append(rel.validation_reason)
            continue

        if rel.source_concept_id not in concept_map or rel.target_concept_id not in concept_map:
            rel.validation_status = "rejected"
            rel.validation_reason = "Missing prerequisite or target concept reference."
            warnings.append(rel.validation_reason)
            continue

        if rel.validation_status == "rejected":
            continue

        edge_key = (rel.source_concept_id, rel.target_concept_id)
        edge_lookup[edge_key] = rel
        dag.add_edge(
            rel.source_concept_id,
            rel.target_concept_id,
            confidence=rel.confidence_score,
            created_by=rel.created_by,
        )

    # Break any cycles by rejecting the lowest-confidence AI edge in each cycle
    while not nx.is_directed_acyclic_graph(dag):
        cycle_edges = nx.find_cycle(dag, orientation="original")
        candidates: list[tuple[int, float, uuid.UUID, uuid.UUID]] = []
        for u, v, _ in cycle_edges:
            rel = edge_lookup.get((u, v))
            priority = 1 if (rel and rel.created_by == "student") else 0
            conf = rel.confidence_score if rel else 0.0
            candidates.append((priority, conf, u, v))
        candidates.sort(key=lambda item: (item[0], item[1]))
        _, _, drop_u, drop_v = candidates[0]
        dag.remove_edge(drop_u, drop_v)
        dropped_rel = edge_lookup.get((drop_u, drop_v))
        if dropped_rel is not None:
            src_name = concept_map[drop_u].name
            tgt_name = concept_map[drop_v].name
            reason = f"Rejected to break prerequisite cycle involving '{src_name}' -> '{tgt_name}'."
            dropped_rel.validation_status = "rejected"
            dropped_rel.validation_reason = reason
            warnings.append(reason)

    # Validate surviving prerequisite edges via conceptual dependency & confidence without
    # rejecting edges solely because source difficulty > target difficulty.
    for (u, v), rel in edge_lookup.items():
        if not dag.has_edge(u, v):
            continue
        src_concept = concept_map[u]
        tgt_concept = concept_map[v]
        existing_note = (rel.validation_reason or "").strip()
        if existing_note.startswith("Difficulty mismatch:") or existing_note.startswith(
            "Passed DAG"
        ) or existing_note.startswith("Validated conceptual") or existing_note.startswith(
            "Questionable dependency"
        ):
            existing_note = ""

        conceptual_link = _has_conceptual_dependency(src_concept, tgt_concept)
        conf_pct = round(rel.confidence_score * 100)

        if rel.created_by == "student":
            rel.validation_status = "validated"
            rel.validation_reason = (
                f"Confirmed by student as prerequisite '{src_concept.name}' -> '{tgt_concept.name}'."
            )
        elif rel.confidence_score < 0.45:
            rel.validation_status = "pending"
            msg = (
                f"Questionable dependency flagged for review: '{src_concept.name}' -> '{tgt_concept.name}' "
                f"has low AI confidence ({conf_pct}%)."
            )
            rel.validation_reason = msg
            warnings.append(msg)
        elif src_concept.difficulty_level > tgt_concept.difficulty_level + 1:
            if rel.confidence_score >= 0.70 or conceptual_link:
                rel.validation_status = "validated"
                detail = f" {existing_note}" if existing_note else ""
                rel.validation_reason = (
                    f"Validated conceptual dependency '{src_concept.name}' -> '{tgt_concept.name}' "
                    f"(acyclic DAG, confidence {conf_pct}%; difficulty {src_concept.difficulty_level} -> "
                    f"{tgt_concept.difficulty_level} allowed for foundational models/architectures).{detail}"
                )
            else:
                rel.validation_status = "pending"
                msg = (
                    f"Questionable dependency flagged for review: '{src_concept.name}' "
                    f"(difficulty {src_concept.difficulty_level}) -> '{tgt_concept.name}' "
                    f"(difficulty {tgt_concept.difficulty_level}) has moderate confidence ({conf_pct}%) "
                    f"and weak lexical overlap."
                )
                rel.validation_reason = msg
                warnings.append(msg)
        else:
            rel.validation_status = "validated"
            detail = f" Rationale: {existing_note}" if existing_note else ""
            rel.validation_reason = (
                f"Validated conceptual dependency '{src_concept.name}' -> '{tgt_concept.name}' "
                f"(acyclic DAG, confidence {conf_pct}%).{detail}"
            )

    validated_count = sum(1 for r in relationships if r.validation_status == "validated")
    pending_count = sum(1 for r in relationships if r.validation_status == "pending")
    rejected_count = sum(1 for r in relationships if r.validation_status == "rejected")
    topo_order = list(nx.topological_sort(dag)) if nx.is_directed_acyclic_graph(dag) else []

    return GraphValidationSummary(
        is_acyclic=nx.is_directed_acyclic_graph(dag),
        validated_count=validated_count,
        pending_count=pending_count,
        rejected_count=rejected_count,
        warnings=warnings,
        topological_order=topo_order,
    )


def check_edge_would_create_cycle(
    concepts: list[Concept],
    relationships: list[ConceptRelationship],
    source_id: uuid.UUID,
    target_id: uuid.UUID,
) -> bool:
    """Return True if adding prerequisite edge source_id -> target_id introduces a cycle."""
    if source_id == target_id:
        return True
    dag = nx.DiGraph()
    for c in concepts:
        dag.add_node(c.id)
    for rel in relationships:
        if rel.relation_type == "prerequisite" and rel.validation_status != "rejected":
            if rel.source_concept_id in dag and rel.target_concept_id in dag:
                dag.add_edge(rel.source_concept_id, rel.target_concept_id)
    if source_id not in dag or target_id not in dag:
        return False
    return nx.has_path(dag, target_id, source_id)


def build_layered_graph_view(
    concepts: list[Concept],
    relationships: list[ConceptRelationship],
    include_rejected: bool = False,
) -> tuple[list[GraphNodeData], list[ConceptRelationship], GraphValidationSummary]:
    """Compute layered DAG coordinates via NetworkX topological generations."""
    summary = validate_prerequisite_edges(concepts, relationships)
    concept_ids = {c.id for c in concepts}

    dag = nx.DiGraph()
    for c in concepts:
        dag.add_node(c.id)
    for rel in relationships:
        if (
            rel.relation_type == "prerequisite"
            and rel.validation_status != "rejected"
            and rel.source_concept_id in concept_ids
            and rel.target_concept_id in concept_ids
        ):
            dag.add_edge(rel.source_concept_id, rel.target_concept_id)

    layer_map: dict[uuid.UUID, int] = {}
    order_map: dict[uuid.UUID, int] = {}
    for layer_idx, generation in enumerate(nx.topological_generations(dag)):
        sorted_gen = sorted(
            generation,
            key=lambda cid: next((c.name.lower() for c in concepts if c.id == cid), ""),
        )
        for pos_idx, cid in enumerate(sorted_gen):
            layer_map[cid] = layer_idx
            order_map[cid] = pos_idx

    nodes = [
        GraphNodeData(
            concept=c,
            layer=layer_map.get(c.id, 0),
            order_in_layer=order_map.get(c.id, 0),
            prerequisite_count=dag.in_degree(c.id),
            dependent_count=dag.out_degree(c.id),
        )
        for c in concepts
    ]
    nodes.sort(key=lambda n: (n.layer, n.order_in_layer, n.concept.name.lower()))

    visible_rels = [
        r
        for r in relationships
        if r.source_concept_id in concept_ids
        and r.target_concept_id in concept_ids
        and (include_rejected or r.validation_status != "rejected")
    ]
    return nodes, visible_rels, summary


def get_concept_ancestors_and_descendants(
    concepts: list[Concept],
    relationships: list[ConceptRelationship],
    concept_id: uuid.UUID,
) -> AncestorChainResult:
    """Return ordered prerequisite chain and dependent concepts for a given concept."""
    concept_map = {c.id: c for c in concepts}
    dag = nx.DiGraph()
    for c in concepts:
        dag.add_node(c.id)
    for rel in relationships:
        if (
            rel.relation_type == "prerequisite"
            and rel.validation_status != "rejected"
            and rel.source_concept_id in concept_map
            and rel.target_concept_id in concept_map
        ):
            dag.add_edge(rel.source_concept_id, rel.target_concept_id)

    if concept_id not in dag:
        return AncestorChainResult(
            concept_id=concept_id,
            ordered_prerequisites=[],
            direct_prerequisites=[],
            dependents=[],
        )

    ancestor_ids = nx.ancestors(dag, concept_id)
    sub = dag.subgraph(ancestor_ids)
    ordered_ids = list(nx.topological_sort(sub)) if ancestor_ids else []
    direct_ids = list(dag.predecessors(concept_id))
    descendant_ids = list(nx.descendants(dag, concept_id))

    return AncestorChainResult(
        concept_id=concept_id,
        ordered_prerequisites=[concept_map[cid] for cid in ordered_ids if cid in concept_map],
        direct_prerequisites=[concept_map[cid] for cid in direct_ids if cid in concept_map],
        dependents=[concept_map[cid] for cid in descendant_ids if cid in concept_map],
    )
