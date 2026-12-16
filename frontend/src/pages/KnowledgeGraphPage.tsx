import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, conceptsApi, documentsApi, graphApi } from "../api/client";
import { LoadingSpinner, StateBanner } from "../components/StateBanner";
import type { DocumentSummary } from "../types/documents";
import type {
  ConceptAncestors,
  ConceptDetail,
  CurriculumAnalysis,
  GraphEdge,
  GraphNode,
  KnowledgeGraphData,
} from "../types/knowledgeGraph";

const NODE_WIDTH = 188;
const NODE_HEIGHT = 72;
const COL_GAP = 250;
const ROW_GAP = 104;
const PADDING_X = 32;
const PADDING_Y = 32;

export function KnowledgeGraphPage() {
  const [subjectFilter, setSubjectFilter] = useState("");
  const [graphData, setGraphData] = useState<KnowledgeGraphData | null>(null);
  const [concepts, setConcepts] = useState<ConceptDetail[]>([]);
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [analysis, setAnalysis] = useState<CurriculumAnalysis | null>(null);

  const [loading, setLoading] = useState(true);
  const [banner, setBanner] = useState<{ variant: "success" | "error" | "info"; message: string } | null>(
    null
  );

  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [ancestors, setAncestors] = useState<ConceptAncestors | null>(null);

  const [showAddConcept, setShowAddConcept] = useState(false);
  const [showAddEdge, setShowAddEdge] = useState(false);
  const [editingConcept, setEditingConcept] = useState(false);

  // Add Concept form state
  const [newDocId, setNewDocId] = useState("");
  const [newName, setNewName] = useState("");
  const [newSubtopic, setNewSubtopic] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [newDifficulty, setNewDifficulty] = useState(2);
  const [newPageRef, setNewPageRef] = useState("");
  const [newFormula, setNewFormula] = useState("");

  // Add Edge form state
  const [edgeSourceId, setEdgeSourceId] = useState("");
  const [edgeTargetId, setEdgeTargetId] = useState("");
  const [edgeType, setEdgeType] = useState<"prerequisite" | "related">("prerequisite");

  // Edit Concept form state
  const [editName, setEditName] = useState("");
  const [editSubtopic, setEditSubtopic] = useState("");
  const [editDesc, setEditDesc] = useState("");
  const [editDifficulty, setEditDifficulty] = useState(2);
  const [editVerified, setEditVerified] = useState(false);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [gData, cList, docsList, analysisData] = await Promise.all([
        graphApi.get(subjectFilter || undefined),
        conceptsApi.list(subjectFilter || undefined),
        documentsApi.list(),
        conceptsApi.analysis(),
      ]);
      setGraphData(gData);
      setConcepts(cList);
      setDocuments(docsList);
      setAnalysis(analysisData);
      if (docsList.length > 0 && !newDocId) {
        setNewDocId(docsList[0].id);
      }
      if (cList.length > 0 && !selectedNodeId) {
        setSelectedNodeId(cList[0].id);
      }
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Failed to load knowledge graph",
      });
    } finally {
      setLoading(false);
    }
  }, [subjectFilter, newDocId, selectedNodeId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const selectedConcept = useMemo(
    () => concepts.find((c) => c.id === selectedNodeId) ?? null,
    [concepts, selectedNodeId]
  );

  useEffect(() => {
    if (!selectedNodeId) {
      setAncestors(null);
      return;
    }
    graphApi
      .ancestors(selectedNodeId)
      .then(setAncestors)
      .catch(() => setAncestors(null));
  }, [selectedNodeId, graphData]);

  useEffect(() => {
    if (selectedConcept) {
      setEditName(selectedConcept.name);
      setEditSubtopic(selectedConcept.subtopic ?? "");
      setEditDesc(selectedConcept.description);
      setEditDifficulty(selectedConcept.difficulty_level);
      setEditVerified(selectedConcept.is_verified);
      setEditingConcept(false);
    }
  }, [selectedConcept]);

  // Compute deterministic SVG coordinates from NetworkX topological layers
  const layout = useMemo(() => {
    const nodes = graphData?.nodes ?? [];
    const positions = new Map<string, { x: number; y: number; node: GraphNode }>();
    let maxLayer = 0;
    let maxOrder = 0;

    for (const n of nodes) {
      const x = PADDING_X + n.layer * COL_GAP;
      const y = PADDING_Y + n.order_in_layer * ROW_GAP;
      positions.set(n.id, { x, y, node: n });
      if (n.layer > maxLayer) maxLayer = n.layer;
      if (n.order_in_layer > maxOrder) maxOrder = n.order_in_layer;
    }

    const width = Math.max(720, PADDING_X * 2 + (maxLayer + 1) * COL_GAP);
    const height = Math.max(320, PADDING_Y * 2 + (maxOrder + 1) * ROW_GAP);
    return { positions, width, height };
  }, [graphData]);

  const handleValidateGraph = async () => {
    try {
      const summary = await graphApi.validate();
      setBanner({
        variant: summary.warnings.length > 0 ? "info" : "success",
        message: `Validation complete: ${summary.validated_count} validated, ${summary.pending_count} pending, ${summary.rejected_count} rejected.${
          summary.warnings.length ? ` Warnings: ${summary.warnings.join(" | ")}` : ""
        }`,
      });
      await loadAll();
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Validation failed",
      });
    }
  };

  const handleAddConcept = async (e: FormEvent) => {
    e.preventDefault();
    if (!newDocId) return;
    try {
      const created = await conceptsApi.create({
        source_document_id: newDocId,
        name: newName,
        subtopic: newSubtopic || null,
        description: newDesc,
        difficulty_level: newDifficulty,
        source_page_ref: newPageRef || null,
        formulas_json: newFormula.trim() ? [newFormula.trim()] : [],
      });
      setNewName("");
      setNewSubtopic("");
      setNewDesc("");
      setNewPageRef("");
      setNewFormula("");
      setShowAddConcept(false);
      setSelectedNodeId(created.id);
      setBanner({ variant: "success", message: `Added concept "${created.name}".` });
      await loadAll();
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Could not add concept",
      });
    }
  };

  const handleAddEdge = async (e: FormEvent) => {
    e.preventDefault();
    if (!edgeSourceId || !edgeTargetId) return;
    try {
      await graphApi.createRelationship({
        source_concept_id: edgeSourceId,
        target_concept_id: edgeTargetId,
        relation_type: edgeType,
      });
      setShowAddEdge(false);
      setBanner({ variant: "success", message: "Prerequisite relationship added and validated." });
      await loadAll();
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Could not add relationship",
      });
    }
  };

  const handleSaveConceptEdit = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedConcept) return;
    try {
      await conceptsApi.update(selectedConcept.id, {
        name: editName,
        subtopic: editSubtopic || null,
        description: editDesc,
        difficulty_level: editDifficulty,
        is_verified: editVerified,
      });
      setEditingConcept(false);
      setBanner({ variant: "success", message: "Concept updated." });
      await loadAll();
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Failed to update concept",
      });
    }
  };

  const handleDeleteConcept = async (concept: ConceptDetail) => {
    if (!window.confirm(`Remove concept "${concept.name}" from your knowledge graph?`)) return;
    try {
      await conceptsApi.remove(concept.id);
      setSelectedNodeId(null);
      setBanner({ variant: "success", message: `Removed "${concept.name}".` });
      await loadAll();
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Failed to delete concept",
      });
    }
  };

  const handleEdgeAction = async (
    edge: GraphEdge,
    status: "validated" | "rejected" | "delete"
  ) => {
    try {
      if (status === "delete") {
        await graphApi.deleteRelationship(edge.id);
      } else {
        await graphApi.updateRelationship(edge.id, status);
      }
      await loadAll();
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Could not update relationship",
      });
    }
  };

  const handleMergeDuplicate = async (sourceId: string, targetId: string) => {
    try {
      const merged = await conceptsApi.merge(sourceId, targetId);
      setSelectedNodeId(merged.id);
      setBanner({ variant: "success", message: `Merged duplicate into "${merged.name}".` });
      await loadAll();
    } catch (err) {
      setBanner({
        variant: "error",
        message: err instanceof ApiError ? err.message : "Merge failed",
      });
    }
  };

  const incidentEdges = useMemo(
    () =>
      (graphData?.edges ?? []).filter(
        (e) => e.source_concept_id === selectedNodeId || e.target_concept_id === selectedNodeId
      ),
    [graphData, selectedNodeId]
  );

  if (loading && !graphData) {
    return <LoadingSpinner label="Building NetworkX knowledge graph..." />;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Concept Knowledge Graph</h1>
          <p className="mt-1 text-sm text-slate-600">
            Inspect, verify, and curate prerequisite relationships validated as a Directed Acyclic
            Graph (NetworkX).
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Filter by subject"
            value={subjectFilter}
            onChange={(e) => setSubjectFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">All Subjects</option>
            {(graphData?.subjects ?? []).map((subj) => (
              <option key={subj} value={subj}>
                {subj}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={handleValidateGraph}
            className="rounded-lg border border-academic-700 px-3.5 py-2 text-xs font-semibold text-academic-700 hover:bg-academic-50 transition"
          >
            Validate DAG
          </button>
          <button
            type="button"
            onClick={() => setShowAddConcept((p) => !p)}
            disabled={documents.length === 0}
            className="rounded-lg bg-academic-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-academic-800 disabled:opacity-50 transition"
          >
            + Add Concept
          </button>
          <button
            type="button"
            onClick={() => setShowAddEdge((p) => !p)}
            disabled={concepts.length < 2}
            className="rounded-lg border border-slate-300 px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50 transition"
          >
            + Add Prerequisite Edge
          </button>
        </div>
      </div>

      {banner && <StateBanner variant={banner.variant} message={banner.message} />}

      {graphData && (
        <div className="bg-white rounded-xl border border-slate-200 px-5 py-3 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex flex-wrap items-center gap-3">
            <span className="font-semibold text-slate-800">
              Graph Integrity:{" "}
              <span className={graphData.validation.is_acyclic ? "text-emerald-700" : "text-rose-700"}>
                {graphData.validation.is_acyclic ? "Valid DAG (Acyclic)" : "Cycle Detected"}
              </span>
            </span>
            <span className="text-slate-500">
              {graphData.nodes.length} concept(s) • {graphData.validation.validated_count} validated •{" "}
              {graphData.validation.pending_count} pending • {graphData.validation.rejected_count}{" "}
              rejected
            </span>
          </div>
          {graphData.validation.warnings.length > 0 && (
            <span className="text-amber-700 font-medium">
              {graphData.validation.warnings[0]}
            </span>
          )}
        </div>
      )}

      {/* Optional Add Concept Form */}
      {showAddConcept && (
        <form
          onSubmit={handleAddConcept}
          className="bg-white rounded-xl border border-slate-200 p-5 space-y-4"
        >
          <h2 className="text-sm font-bold text-slate-900">Add Concept Anchored to Document</h2>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Source Document</label>
              <select
                value={newDocId}
                onChange={(e) => setNewDocId(e.target.value)}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm bg-white"
              >
                {documents.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.title}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Concept Name</label>
              <input
                type="text"
                required
                minLength={2}
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="e.g., Chain Rule"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Subtopic (Optional)</label>
              <input
                type="text"
                value={newSubtopic}
                onChange={(e) => setNewSubtopic(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div className="sm:col-span-2">
              <label className="block text-xs font-medium text-slate-700">Description</label>
              <input
                type="text"
                required
                minLength={4}
                value={newDesc}
                onChange={(e) => setNewDesc(e.target.value)}
                placeholder="Concise explanation grounded in your notes"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-xs font-medium text-slate-700">Difficulty (1-5)</label>
                <input
                  type="number"
                  min={1}
                  max={5}
                  value={newDifficulty}
                  onChange={(e) => setNewDifficulty(Number(e.target.value))}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">Page Ref</label>
                <input
                  type="text"
                  value={newPageRef}
                  onChange={(e) => setNewPageRef(e.target.value)}
                  placeholder="Page 3"
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
            </div>
            <div className="sm:col-span-3">
              <label className="block text-xs font-medium text-slate-700">
                Key Formula (Optional)
              </label>
              <input
                type="text"
                value={newFormula}
                onChange={(e) => setNewFormula(e.target.value)}
                placeholder="e.g., d/dx f(g(x)) = f'(g(x)) * g'(x)"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-mono"
              />
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowAddConcept(false)}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-600"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded-lg bg-academic-700 px-4 py-1.5 text-xs font-semibold text-white"
            >
              Save Concept
            </button>
          </div>
        </form>
      )}

      {/* Optional Add Prerequisite Edge Form */}
      {showAddEdge && (
        <form
          onSubmit={handleAddEdge}
          className="bg-white rounded-xl border border-slate-200 p-5 space-y-3"
        >
          <h2 className="text-sm font-bold text-slate-900">
            Add Relationship Edge (Source → Target)
          </h2>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">
                Prerequisite / Source Concept
              </label>
              <select
                value={edgeSourceId}
                onChange={(e) => setEdgeSourceId(e.target.value)}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm bg-white"
              >
                <option value="">Select source...</option>
                {concepts.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">
                Dependent / Target Concept
              </label>
              <select
                value={edgeTargetId}
                onChange={(e) => setEdgeTargetId(e.target.value)}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm bg-white"
              >
                <option value="">Select target...</option>
                {concepts.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Relation Type</label>
              <select
                value={edgeType}
                onChange={(e) => setEdgeType(e.target.value as "prerequisite" | "related")}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm bg-white"
              >
                <option value="prerequisite">Prerequisite (Directed)</option>
                <option value="related">Related Concept</option>
              </select>
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowAddEdge(false)}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-600"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded-lg bg-academic-700 px-4 py-1.5 text-xs font-semibold text-white"
            >
              Add Edge
            </button>
          </div>
        </form>
      )}

      {/* Main Split: Visual DAG + Concept Inspector */}
      {concepts.length === 0 ? (
        <div className="bg-white rounded-xl border border-slate-200 p-8 text-center space-y-2">
          <p className="text-sm font-semibold text-slate-800">
            No concepts mapped in your knowledge graph yet.
          </p>
          <p className="text-xs text-slate-500">
            Upload study materials with AI concept extraction enabled, or click "+ Add Concept"
            above to map concepts from an uploaded document.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
          {/* Layered SVG Graph */}
          <div className="xl:col-span-2 bg-white rounded-xl border border-slate-200 p-4 space-y-3 overflow-x-auto">
            <div className="flex items-center justify-between text-xs text-slate-500 px-1">
              <span>Topological Prerequisite Flow (Left = Foundational → Right = Advanced)</span>
              <span>Click a node to inspect</span>
            </div>

            <svg
              width={layout.width}
              height={layout.height}
              className="border border-slate-100 rounded-lg bg-slate-50/70"
              role="img"
              aria-label="Concept prerequisite knowledge graph"
            >
              <defs>
                <marker
                  id="arrow-valid"
                  markerWidth="8"
                  markerHeight="8"
                  refX="7"
                  refY="3"
                  orient="auto"
                >
                  <path d="M0,0 L0,6 L8,3 z" fill="#2454a4" />
                </marker>
                <marker
                  id="arrow-pending"
                  markerWidth="8"
                  markerHeight="8"
                  refX="7"
                  refY="3"
                  orient="auto"
                >
                  <path d="M0,0 L0,6 L8,3 z" fill="#d97706" />
                </marker>
              </defs>

              {/* Edges */}
              {(graphData?.edges ?? []).map((edge) => {
                const src = layout.positions.get(edge.source_concept_id);
                const tgt = layout.positions.get(edge.target_concept_id);
                if (!src || !tgt) return null;
                const x1 = src.x + NODE_WIDTH;
                const y1 = src.y + NODE_HEIGHT / 2;
                const x2 = tgt.x;
                const y2 = tgt.y + NODE_HEIGHT / 2;
                const isPrereq = edge.relation_type === "prerequisite";
                const isPending = edge.validation_status === "pending";
                const stroke = !isPrereq ? "#94a3b8" : isPending ? "#d97706" : "#2454a4";
                return (
                  <line
                    key={edge.id}
                    x1={x1}
                    y1={y1}
                    x2={x2}
                    y2={y2}
                    stroke={stroke}
                    strokeWidth={isPrereq ? 2 : 1.5}
                    strokeDasharray={!isPrereq ? "4 4" : isPending ? "6 3" : undefined}
                    markerEnd={
                      isPrereq
                        ? isPending
                          ? "url(#arrow-pending)"
                          : "url(#arrow-valid)"
                        : undefined
                    }
                  />
                );
              })}

              {/* Nodes */}
              {Array.from(layout.positions.values()).map(({ x, y, node }) => {
                const isSelected = node.id === selectedNodeId;
                return (
                  <g
                    key={node.id}
                    transform={`translate(${x}, ${y})`}
                    onClick={() => setSelectedNodeId(node.id)}
                    className="cursor-pointer"
                  >
                    <rect
                      width={NODE_WIDTH}
                      height={NODE_HEIGHT}
                      rx={10}
                      fill={isSelected ? "#e6edf7" : "#ffffff"}
                      stroke={isSelected ? "#1b4080" : node.is_verified ? "#10b981" : "#cbd5e1"}
                      strokeWidth={isSelected ? 2.5 : 1.5}
                    />
                    <text
                      x={12}
                      y={24}
                      className="fill-slate-900 text-xs font-semibold"
                    >
                      {node.name.length > 22 ? `${node.name.slice(0, 21)}…` : node.name}
                    </text>
                    <text x={12} y={42} className="fill-slate-500 text-[11px]">
                      Diff {node.difficulty_level}/5 •{" "}
                      {node.is_verified ? "Verified" : "Unverified"}
                    </text>
                    <text x={12} y={58} className="fill-slate-400 text-[10px]">
                      {node.prerequisite_count} prereq • {node.dependent_count} dep
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>

          {/* Concept Inspector & Curation Sidebar */}
          <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
            {!selectedConcept ? (
              <p className="text-sm text-slate-500">Select a concept node to inspect details.</p>
            ) : editingConcept ? (
              <form onSubmit={handleSaveConceptEdit} className="space-y-3">
                <h2 className="text-sm font-bold text-slate-900">Edit Concept</h2>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Name</label>
                  <input
                    type="text"
                    required
                    value={editName}
                    onChange={(e) => setEditName(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Subtopic</label>
                  <input
                    type="text"
                    value={editSubtopic}
                    onChange={(e) => setEditSubtopic(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Description</label>
                  <textarea
                    rows={3}
                    required
                    value={editDesc}
                    onChange={(e) => setEditDesc(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                  />
                </div>
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <label className="block text-xs font-medium text-slate-700">Difficulty</label>
                    <input
                      type="number"
                      min={1}
                      max={5}
                      value={editDifficulty}
                      onChange={(e) => setEditDifficulty(Number(e.target.value))}
                      className="mt-1 w-20 rounded-lg border border-slate-300 px-2 py-1 text-sm"
                    />
                  </div>
                  <label className="flex items-center gap-2 text-xs font-medium text-slate-700 mt-4">
                    <input
                      type="checkbox"
                      checked={editVerified}
                      onChange={(e) => setEditVerified(e.target.checked)}
                    />
                    Student Verified
                  </label>
                </div>
                <div className="flex gap-2 justify-end">
                  <button
                    type="button"
                    onClick={() => setEditingConcept(false)}
                    className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    className="rounded-lg bg-academic-700 px-3 py-1.5 text-xs font-semibold text-white"
                  >
                    Save Changes
                  </button>
                </div>
              </form>
            ) : (
              <>
                <div className="flex items-start justify-between gap-2 border-b border-slate-200 pb-3">
                  <div>
                    <h2 className="text-base font-bold text-slate-900">{selectedConcept.name}</h2>
                    <p className="text-xs text-slate-500">
                      {selectedConcept.topic_name || "General"}
                      {selectedConcept.subtopic ? ` • ${selectedConcept.subtopic}` : ""} • Diff{" "}
                      {selectedConcept.difficulty_level}/5
                    </p>
                  </div>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                      selectedConcept.is_verified
                        ? "bg-emerald-100 text-emerald-800"
                        : "bg-slate-100 text-slate-600"
                    }`}
                  >
                    {selectedConcept.is_verified ? "Verified" : "AI Extracted"}
                  </span>
                </div>

                <p className="text-sm text-slate-700">{selectedConcept.description}</p>

                {selectedConcept.source_page_ref && (
                  <p className="text-xs text-slate-500">
                    Source: {selectedConcept.source_document_title ?? "Document"} (
                    {selectedConcept.source_page_ref})
                  </p>
                )}

                {selectedConcept.formulas_json.length > 0 && (
                  <div className="rounded bg-slate-50 border border-slate-200 p-2 text-xs font-mono text-slate-800">
                    {selectedConcept.formulas_json.join("; ")}
                  </div>
                )}

                {ancestors && (
                  <div className="space-y-1.5 border-t border-slate-100 pt-3 text-xs">
                    <p className="font-semibold text-slate-700">Foundational Prerequisite Chain:</p>
                    {ancestors.ordered_prerequisites.length === 0 ? (
                      <p className="text-slate-500">No prerequisites (foundational node).</p>
                    ) : (
                      <p className="text-academic-700 font-medium">
                        {ancestors.ordered_prerequisites.map((p) => p.name).join(" → ")} →{" "}
                        {selectedConcept.name}
                      </p>
                    )}
                  </div>
                )}

                {incidentEdges.length > 0 && (
                  <div className="space-y-2 border-t border-slate-100 pt-3">
                    <p className="text-xs font-semibold text-slate-700">Connected Relationships</p>
                    <ul className="space-y-1.5 text-xs">
                      {incidentEdges.map((edge) => (
                        <li
                          key={edge.id}
                          className="rounded border border-slate-200 p-2 flex flex-col gap-1"
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-medium text-slate-800">
                              {edge.source_concept_name} → {edge.target_concept_name}
                            </span>
                            <span className="capitalize text-slate-500">
                              {edge.validation_status}
                            </span>
                          </div>
                          <div className="flex gap-2">
                            {edge.validation_status !== "validated" && (
                              <button
                                type="button"
                                onClick={() => handleEdgeAction(edge, "validated")}
                                className="text-emerald-700 font-semibold hover:underline"
                              >
                                Confirm
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() => handleEdgeAction(edge, "delete")}
                              className="text-rose-700 font-semibold hover:underline"
                            >
                              Remove
                            </button>
                          </div>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                <div className="flex gap-2 pt-2 border-t border-slate-100">
                  <button
                    type="button"
                    onClick={() => setEditingConcept(true)}
                    className="rounded-lg border border-academic-700 px-3 py-1.5 text-xs font-semibold text-academic-700 hover:bg-academic-50"
                  >
                    Edit / Verify
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDeleteConcept(selectedConcept)}
                    className="rounded-lg border border-rose-200 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-50"
                  >
                    Delete
                  </button>
                </div>
              </>
            )}
          </div>
        </div>
      )}

      {/* Duplicate & Conflict Analysis Panel */}
      {analysis &&
        (analysis.duplicate_topics.length > 0 ||
          analysis.duplicate_concepts.length > 0 ||
          analysis.conflicting_concepts.length > 0) && (
          <div className="bg-white rounded-xl border border-amber-200 p-5 space-y-4">
            <h2 className="text-base font-bold text-slate-900">
              Duplicate & Conflicting Material Detection (TF-IDF)
            </h2>

            {analysis.duplicate_concepts.length > 0 && (
              <div className="space-y-2">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-600">
                  Potential Duplicate Concepts
                </h3>
                {analysis.duplicate_concepts.map((dup) => (
                  <div
                    key={`${dup.concept_a_id}-${dup.concept_b_id}`}
                    className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 rounded-lg border border-slate-200 p-3 text-xs"
                  >
                    <span>
                      <strong>{dup.concept_a_name}</strong> &amp;{" "}
                      <strong>{dup.concept_b_name}</strong> (similarity{" "}
                      {Math.round(dup.similarity * 100)}%)
                    </span>
                    <button
                      type="button"
                      onClick={() => handleMergeDuplicate(dup.concept_b_id, dup.concept_a_id)}
                      className="rounded border border-academic-700 px-2.5 py-1 font-semibold text-academic-700 hover:bg-academic-50"
                    >
                      Merge into {dup.concept_a_name}
                    </button>
                  </div>
                ))}
              </div>
            )}

            {analysis.conflicting_concepts.length > 0 && (
              <div className="space-y-2">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-rose-700">
                  Conflicting Definitions / Formulas Across Documents
                </h3>
                {analysis.conflicting_concepts.map((conf) => (
                  <div
                    key={`${conf.concept_a_id}-${conf.concept_b_id}`}
                    className="rounded-lg border border-rose-200 bg-rose-50/50 p-3 text-xs space-y-1"
                  >
                    <p className="font-semibold text-rose-900">
                      {conf.concept_a_name}: {conf.conflict_reason}
                    </p>
                    <p className="text-slate-700">A: {conf.concept_a_summary}</p>
                    <p className="text-slate-700">B: {conf.concept_b_summary}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
    </div>
  );
}
