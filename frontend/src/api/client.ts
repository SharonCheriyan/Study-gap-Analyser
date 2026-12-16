import type {
  AuthUser,
  ProfileUpdatePayload,
  RegisterPayload,
  StudentProfile,
  TokenResponse,
} from "../types/auth";
import type {
  DashboardSummary,
  DocumentExtractedContent,
  DocumentSearchHit,
  DocumentSummary,
  ExtractedTopic,
} from "../types/documents";
import type {
  ConceptAncestors,
  ConceptCreatePayload,
  ConceptDetail,
  ConceptUpdatePayload,
  CurriculumAnalysis,
  GraphEdge,
  GraphValidationSummary,
  KnowledgeGraphData,
} from "../types/knowledgeGraph";
import type {
  QuestionGenerationBatch,
  QuestionItem,
} from "../types/questions";
import type {
  AssessmentDetail,
  AssessmentSummary,
  NextQuestionPayload,
  SubmitResponseResult,
} from "../types/assessments";
import type {
  ConceptMastery,
  MasteryHistoryPoint,
  MisconceptionItem,
  RootCauseOverview,
} from "../types/mastery";
import type { RoadmapItem, RoadmapSummary } from "../types/roadmap";

const rawApiBase = (import.meta.env.VITE_API_BASE_URL ?? "/api/v1").trim().replace(/\/+$/, "");
const API_BASE = rawApiBase || "/api/v1";

const ACCESS_KEY = "studygap_access_token";
const REFRESH_KEY = "studygap_refresh_token";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export const tokenStorage = {
  getAccess: () => localStorage.getItem(ACCESS_KEY),
  getRefresh: () => localStorage.getItem(REFRESH_KEY),
  setTokens: (tokens: TokenResponse) => {
    localStorage.setItem(ACCESS_KEY, tokens.access_token);
    localStorage.setItem(REFRESH_KEY, tokens.refresh_token);
  },
  clear: () => {
    localStorage.removeItem(ACCESS_KEY);
    localStorage.removeItem(REFRESH_KEY);
  },
};

async function parseErrorMessage(response: Response): Promise<string> {
  try {
    const data = await response.json();
    if (typeof data?.detail === "string") return data.detail;
    if (Array.isArray(data?.detail)) {
      return data.detail.map((item: { msg?: string }) => item.msg ?? "Invalid input").join("; ");
    }
  } catch {
    // Ignore non-JSON error body
  }
  return `Request failed with status ${response.status}`;
}

async function tryRefreshTokens(): Promise<boolean> {
  const refreshToken = tokenStorage.getRefresh();
  if (!refreshToken) return false;
  const refreshResp = await fetch(`${API_BASE}/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refreshToken }),
  });
  if (refreshResp.ok) {
    const nextTokens: TokenResponse = await refreshResp.json();
    tokenStorage.setTokens(nextTokens);
    return true;
  }
  tokenStorage.clear();
  return false;
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  authenticated = false
): Promise<T> {
  const headers = new Headers(options.headers);
  if (!headers.has("Content-Type") && options.body && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (authenticated) {
    const token = tokenStorage.getAccess();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
  }

  let response = await fetch(`${API_BASE}${path}`, { ...options, headers });

  if (response.status === 401 && authenticated && (await tryRefreshTokens())) {
    const nextAccess = tokenStorage.getAccess();
    if (nextAccess) {
      headers.set("Authorization", `Bearer ${nextAccess}`);
    }
    response = await fetch(`${API_BASE}${path}`, { ...options, headers });
  }

  if (!response.ok) {
    throw new ApiError(response.status, await parseErrorMessage(response));
  }
  return response.json() as Promise<T>;
}

function uploadWithProgress(
  formData: FormData,
  onProgress?: (percent: number) => void
): Promise<DocumentSummary> {
  const sendXhr = (allowRetry: boolean): Promise<DocumentSummary> =>
    new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${API_BASE}/documents/upload`);
      const token = tokenStorage.getAccess();
      if (token) {
        xhr.setRequestHeader("Authorization", `Bearer ${token}`);
      }

      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && onProgress) {
          onProgress(Math.round((event.loaded / event.total) * 100));
        }
      };

      xhr.onload = async () => {
        if (xhr.status === 401 && allowRetry && (await tryRefreshTokens())) {
          try {
            const retried = await sendXhr(false);
            resolve(retried);
          } catch (err) {
            reject(err);
          }
          return;
        }
        if (xhr.status >= 200 && xhr.status < 300) {
          try {
            resolve(JSON.parse(xhr.responseText) as DocumentSummary);
          } catch {
            reject(new ApiError(xhr.status, "Invalid server response"));
          }
          return;
        }
        let message = `Upload failed with status ${xhr.status}`;
        try {
          const errJson = JSON.parse(xhr.responseText);
          if (typeof errJson?.detail === "string") {
            message = errJson.detail;
          }
        } catch {
          // Ignore non-JSON error
        }
        reject(new ApiError(xhr.status, message));
      };

      xhr.onerror = () => {
        reject(new ApiError(0, "Network error while uploading file"));
      };

      xhr.send(formData);
    });

  return sendXhr(true);
}

export const authApi = {
  register: (payload: RegisterPayload) =>
    request<TokenResponse>("/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  login: (email: string, password: string) =>
    request<TokenResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  logout: (refreshToken: string | null) =>
    request<{ message: string }>(
      "/auth/logout",
      {
        method: "POST",
        body: JSON.stringify({ refresh_token: refreshToken }),
      },
      true
    ),
  me: () => request<AuthUser>("/auth/me", {}, true),
  requestPasswordReset: (email: string) =>
    request<{ message: string; dev_reset_token?: string | null }>(
      "/auth/password-reset/request",
      {
        method: "POST",
        body: JSON.stringify({ email }),
      }
    ),
  confirmPasswordReset: (token: string, new_password: string) =>
    request<{ message: string }>("/auth/password-reset/confirm", {
      method: "POST",
      body: JSON.stringify({ token, new_password }),
    }),
};

export const profileApi = {
  get: () => request<StudentProfile>("/profile", {}, true),
  update: (payload: ProfileUpdatePayload) =>
    request<StudentProfile>(
      "/profile",
      {
        method: "PATCH",
        body: JSON.stringify(payload),
      },
      true
    ),
  deleteData: (delete_account: boolean) =>
    request<{ message: string }>(
      "/profile/data",
      {
        method: "DELETE",
        body: JSON.stringify({ delete_account }),
      },
      true
    ),
};

export const documentsApi = {
  upload: (
    file: File,
    options?: {
      subject?: string;
      docType?: string;
      replaceExisting?: boolean;
      onProgress?: (percent: number) => void;
    }
  ) => {
    const formData = new FormData();
    formData.append("file", file);
    if (options?.subject?.trim()) {
      formData.append("subject", options.subject.trim());
    }
    if (options?.docType) {
      formData.append("doc_type", options.docType);
    }
    if (options?.replaceExisting) {
      formData.append("replace_existing", "true");
    }
    return uploadWithProgress(formData, options?.onProgress);
  },
  list: () => request<DocumentSummary[]>("/documents", {}, true),
  search: (q: string, limit = 8) =>
    request<DocumentSearchHit[]>(
      `/documents/search?q=${encodeURIComponent(q)}&limit=${limit}`,
      {},
      true
    ),
  get: (id: string) => request<DocumentSummary>(`/documents/${id}`, {}, true),
  getExtracted: (id: string) =>
    request<DocumentExtractedContent>(`/documents/${id}/extracted`, {}, true),
  reprocess: (
    id: string,
    options?: { retryFailedOnly?: boolean; replaceExisting?: boolean }
  ) => {
    const params = new URLSearchParams();
    if (options?.retryFailedOnly) params.set("retry_failed_only", "true");
    if (options?.replaceExisting) params.set("replace_existing", "true");
    const qs = params.toString();
    return request<DocumentSummary>(
      `/documents/${id}/reprocess${qs ? `?${qs}` : ""}`,
      { method: "POST" },
      true
    );
  },
  remove: (id: string) =>
    request<{ message: string }>(`/documents/${id}`, { method: "DELETE" }, true),
};

export const dashboardApi = {
  summary: () => request<DashboardSummary>("/dashboard/summary", {}, true),
};

export const conceptsApi = {
  list: (subject?: string) =>
    request<ConceptDetail[]>(
      subject ? `/concepts?subject=${encodeURIComponent(subject)}` : "/concepts",
      {},
      true
    ),
  create: (payload: ConceptCreatePayload) =>
    request<ConceptDetail>(
      "/concepts",
      { method: "POST", body: JSON.stringify(payload) },
      true
    ),
  update: (id: string, payload: ConceptUpdatePayload) =>
    request<ConceptDetail>(
      `/concepts/${id}`,
      { method: "PATCH", body: JSON.stringify(payload) },
      true
    ),
  remove: (id: string) =>
    request<{ message: string }>(`/concepts/${id}`, { method: "DELETE" }, true),
  updateTopic: (
    topicId: string,
    payload: { name?: string; subject?: string; review_status?: "extracted" | "verified" | "rejected" }
  ) =>
    request<ExtractedTopic>(
      `/concepts/topics/${topicId}`,
      { method: "PATCH", body: JSON.stringify(payload) },
      true
    ),
  deleteTopic: (topicId: string) =>
    request<{ message: string }>(`/concepts/topics/${topicId}`, { method: "DELETE" }, true),
  merge: (sourceId: string, targetConceptId: string) =>
    request<ConceptDetail>(
      `/concepts/${sourceId}/merge`,
      { method: "POST", body: JSON.stringify({ target_concept_id: targetConceptId }) },
      true
    ),
  analysis: () => request<CurriculumAnalysis>("/concepts/analysis", {}, true),
};

export const graphApi = {
  get: (subject?: string) =>
    request<KnowledgeGraphData>(
      subject ? `/graph?subject=${encodeURIComponent(subject)}` : "/graph",
      {},
      true
    ),
  validate: () =>
    request<GraphValidationSummary>("/graph/validate", { method: "POST" }, true),
  createRelationship: (payload: {
    source_concept_id: string;
    target_concept_id: string;
    relation_type: "prerequisite" | "related";
  }) =>
    request<GraphEdge>(
      "/graph/relationships",
      { method: "POST", body: JSON.stringify(payload) },
      true
    ),
  updateRelationship: (
    id: string,
    validation_status: "validated" | "rejected" | "pending"
  ) =>
    request<GraphEdge>(
      `/graph/relationships/${id}`,
      { method: "PATCH", body: JSON.stringify({ validation_status }) },
      true
    ),
  deleteRelationship: (id: string) =>
    request<{ message: string }>(`/graph/relationships/${id}`, { method: "DELETE" }, true),
  ancestors: (conceptId: string) =>
    request<ConceptAncestors>(`/graph/concepts/${conceptId}/ancestors`, {}, true),
};

export const questionsApi = {
  list: (params?: {
    subject?: string;
    conceptId?: string;
    questionType?: string;
    includeInactive?: boolean;
  }) => {
    const q = new URLSearchParams();
    if (params?.subject) q.set("subject", params.subject);
    if (params?.conceptId) q.set("concept_id", params.conceptId);
    if (params?.questionType) q.set("question_type", params.questionType);
    if (params?.includeInactive) q.set("include_inactive", "true");
    const qs = q.toString();
    return request<QuestionItem[]>(qs ? `/questions?${qs}` : "/questions", {}, true);
  },
  generateBank: (payload: {
    subject?: string;
    concept_ids?: string[];
    questions_per_concept: number;
    question_types: string[];
    bloom_levels: number[];
  }) =>
    request<QuestionGenerationBatch>(
      "/questions/generate",
      { method: "POST", body: JSON.stringify(payload) },
      true
    ),
  generateDynamic: (payload: {
    concept_id: string;
    count: number;
    question_types: string[];
    bloom_levels: number[];
  }) =>
    request<QuestionGenerationBatch>(
      "/questions/generate-dynamic",
      { method: "POST", body: JSON.stringify(payload) },
      true
    ),
  remove: (id: string) =>
    request<{ message: string }>(`/questions/${id}`, { method: "DELETE" }, true),
};

export const assessmentsApi = {
  start: (payload: {
    subject?: string;
    mode: "diagnostic" | "adaptive" | "reassessment";
    target_concept_ids?: string[];
  }) =>
    request<AssessmentSummary>(
      "/assessments",
      { method: "POST", body: JSON.stringify(payload) },
      true
    ),
  list: () => request<AssessmentSummary[]>("/assessments", {}, true),
  getDetail: (id: string) => request<AssessmentDetail>(`/assessments/${id}`, {}, true),
  nextQuestion: (id: string) =>
    request<NextQuestionPayload>(`/assessments/${id}/next-question`, {}, true),
  submitResponse: (
    id: string,
    payload: { question_id: string; answer: unknown; response_time_seconds?: number }
  ) =>
    request<SubmitResponseResult>(
      `/assessments/${id}/responses`,
      { method: "POST", body: JSON.stringify(payload) },
      true
    ),
  complete: (id: string) =>
    request<AssessmentSummary>(`/assessments/${id}/complete`, { method: "POST" }, true),
};

export const masteryApi = {
  list: (subject?: string) =>
    request<ConceptMastery[]>(
      subject ? `/mastery?subject=${encodeURIComponent(subject)}` : "/mastery",
      {},
      true
    ),
  history: (conceptId: string) =>
    request<MasteryHistoryPoint[]>(`/mastery/concepts/${conceptId}/history`, {}, true),
  misconceptions: () => request<MisconceptionItem[]>("/mastery/misconceptions", {}, true),
};

export const rootCauseApi = {
  findings: () => request<RootCauseOverview>("/root-cause/findings", {}, true),
  analyze: () => request<RootCauseOverview>("/root-cause/analyze", { method: "POST" }, true),
  probe: (findingId: string) =>
    request<AssessmentSummary>(
      `/root-cause/findings/${findingId}/probe`,
      { method: "POST" },
      true
    ),
};

export const roadmapApi = {
  get: () => request<RoadmapSummary>("/roadmap", {}, true),
  regenerate: () => request<RoadmapSummary>("/roadmap/regenerate", { method: "POST" }, true),
  updateStatus: (itemId: string, status: "pending" | "in_progress" | "completed") =>
    request<RoadmapItem>(
      `/roadmap/items/${itemId}`,
      { method: "PATCH", body: JSON.stringify({ status }) },
      true
    ),
  reassess: (itemId: string) =>
    request<AssessmentSummary>(
      `/roadmap/items/${itemId}/reassess`,
      { method: "POST" },
      true
    ),
};
