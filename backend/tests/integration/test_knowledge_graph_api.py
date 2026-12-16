import fitz
from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123", "full_name": "Graph Tester"},
    )
    assert resp.status_code == 201
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _upload_sample_pdf(client: TestClient, headers: dict[str, str], title: str) -> str:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), title, fontsize=16)
    page.insert_text((72, 110), "Derivatives, chain rule, and backpropagation notes.", fontsize=11)
    pdf_bytes = doc.tobytes()
    doc.close()
    resp = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": (f"{title}.pdf", pdf_bytes, "application/pdf")},
        data={"subject": "Deep Learning"},
    )
    assert resp.status_code == 201
    return resp.json()["id"]


def test_concept_curation_graph_edges_cycles_merge_and_isolation(client: TestClient) -> None:
    headers_a = _auth_headers(client, "graph_a@uni.edu")
    headers_b = _auth_headers(client, "graph_b@uni.edu")

    doc1_id = _upload_sample_pdf(client, headers_a, "Math_Notes")
    doc2_id = _upload_sample_pdf(client, headers_a, "DL_Slides")

    # Create prerequisite chain: Derivatives -> Chain Rule -> Backpropagation
    c_deriv = client.post(
        "/api/v1/concepts",
        headers=headers_a,
        json={
            "source_document_id": doc1_id,
            "name": "Derivatives",
            "description": "Rate of change of a function.",
            "difficulty_level": 1,
            "formulas_json": ["f'(x) = df/dx"],
            "learning_objectives": ["Compute basic derivatives"],
        },
    ).json()

    c_chain = client.post(
        "/api/v1/concepts",
        headers=headers_a,
        json={
            "source_document_id": doc1_id,
            "name": "Chain Rule",
            "description": "Derivative of composite functions.",
            "difficulty_level": 2,
            "formulas_json": ["(f(g(x)))' = f'(g(x))g'(x)"],
        },
    ).json()

    c_backprop = client.post(
        "/api/v1/concepts",
        headers=headers_a,
        json={
            "source_document_id": doc2_id,
            "name": "Backpropagation",
            "description": "Computes neural network gradients via the chain rule.",
            "difficulty_level": 3,
        },
    ).json()

    # Add directed prerequisite edges
    e1 = client.post(
        "/api/v1/graph/relationships",
        headers=headers_a,
        json={
            "source_concept_id": c_deriv["id"],
            "target_concept_id": c_chain["id"],
            "relation_type": "prerequisite",
        },
    )
    assert e1.status_code == 201
    assert e1.json()["validation_status"] == "validated"

    e2 = client.post(
        "/api/v1/graph/relationships",
        headers=headers_a,
        json={
            "source_concept_id": c_chain["id"],
            "target_concept_id": c_backprop["id"],
            "relation_type": "prerequisite",
        },
    )
    assert e2.status_code == 201

    # Cycle Backpropagation -> Derivatives must be rejected
    cycle = client.post(
        "/api/v1/graph/relationships",
        headers=headers_a,
        json={
            "source_concept_id": c_backprop["id"],
            "target_concept_id": c_deriv["id"],
            "relation_type": "prerequisite",
        },
    )
    assert cycle.status_code == 400

    # Verify layered graph and ancestors
    graph = client.get("/api/v1/graph", headers=headers_a).json()
    assert graph["validation"]["is_acyclic"] is True
    assert len(graph["nodes"]) == 3
    layers = {n["name"]: n["layer"] for n in graph["nodes"]}
    assert layers["Derivatives"] < layers["Chain Rule"] < layers["Backpropagation"]

    ancestors = client.get(
        f"/api/v1/graph/concepts/{c_backprop['id']}/ancestors",
        headers=headers_a,
    ).json()
    assert [c["name"] for c in ancestors["ordered_prerequisites"]] == [
        "Derivatives",
        "Chain Rule",
    ]

    # Add duplicate concept in doc2 with conflicting formula, verify analysis & merge
    c_deriv_dup = client.post(
        "/api/v1/concepts",
        headers=headers_a,
        json={
            "source_document_id": doc2_id,
            "name": "Derivatives",
            "description": "Slope of tangent line.",
            "difficulty_level": 1,
            "formulas_json": ["dy/dx = slope"],
        },
    ).json()

    analysis = client.get("/api/v1/concepts/analysis", headers=headers_a).json()
    assert len(analysis["duplicate_concepts"]) >= 1
    assert len(analysis["conflicting_concepts"]) >= 1

    merged = client.post(
        f"/api/v1/concepts/{c_deriv_dup['id']}/merge",
        headers=headers_a,
        json={"target_concept_id": c_deriv["id"]},
    )
    assert merged.status_code == 200
    assert len(merged.json()["formulas_json"]) == 2

    # Edit concept
    edited = client.patch(
        f"/api/v1/concepts/{c_backprop['id']}",
        headers=headers_a,
        json={"difficulty_level": 4, "is_verified": True},
    )
    assert edited.status_code == 200
    assert edited.json()["difficulty_level"] == 4

    # Student B isolation
    assert client.get("/api/v1/concepts", headers=headers_b).json() == []
    assert client.get("/api/v1/graph", headers=headers_b).json()["nodes"] == []
    assert (
        client.patch(
            f"/api/v1/concepts/{c_backprop['id']}",
            headers=headers_b,
            json={"name": "Hacked"},
        ).status_code
        == 404
    )
