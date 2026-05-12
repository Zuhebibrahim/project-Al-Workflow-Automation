import type {
  ConnectorConfig,
  ConnectorListing,
  DeadLetterJob,
  DeadLetterReplayResponse,
  HumanDecisionPayload,
  KnowledgeDocument,
  Metrics,
  RetrievalPreview,
  WorkflowRequestPayload,
  WorkflowRun,
} from "./types";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";
const AUTH_TOKEN_KEY = "wp.auth.token";
const ORG_ID_KEY = "wp.auth.org";

// Known dev tokens shipped in .env.example; the UI nags users that hit
// production with one of these still configured.
export const KNOWN_DEV_TOKENS = new Set(["demo-token", "dev-token", "test-token"]);

export interface ApiErrorBody {
  status: number;
  code: string;
  message: string;
  detail: unknown;
  retry_after?: number;
}

export class ApiError extends Error {
  public readonly status: number;
  public readonly code: string;
  public readonly retryAfter: number | null;
  public readonly detail: unknown;

  constructor(body: ApiErrorBody) {
    super(body.message);
    this.status = body.status;
    this.code = body.code;
    this.retryAfter = body.retry_after ?? null;
    this.detail = body.detail;
  }
}

export function getStoredToken(): string {
  return (
    typeof window !== "undefined"
      ? window.localStorage.getItem(AUTH_TOKEN_KEY) ?? "demo-token"
      : "demo-token"
  );
}

export function setStoredToken(token: string) {
  if (typeof window !== "undefined") {
    window.localStorage.setItem(AUTH_TOKEN_KEY, token);
  }
}

export function getStoredOrg(): string {
  return (
    typeof window !== "undefined"
      ? window.localStorage.getItem(ORG_ID_KEY) ?? "demo-org"
      : "demo-org"
  );
}

export function setStoredOrg(org: string) {
  if (typeof window !== "undefined") {
    window.localStorage.setItem(ORG_ID_KEY, org);
  }
}

function authHeaders(extra: Record<string, string> = {}): Record<string, string> {
  return {
    "Content-Type": "application/json",
    Authorization: `Bearer ${getStoredToken()}`,
    "X-Organization-Id": getStoredOrg(),
    ...extra,
  };
}

function deriveCode(status: number, body: unknown): string {
  // Backend conventions:
  //   { detail: { code, message } } - new style
  //   { detail: "string" }          - legacy
  //   { detail: [...] }             - pydantic 422
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (detail && typeof detail === "object" && !Array.isArray(detail) && "code" in detail) {
      return String((detail as { code: unknown }).code);
    }
  }
  if (status === 401) return "unauthorized";
  if (status === 403) return "forbidden";
  if (status === 404) return "not_found";
  if (status === 409) return "conflict";
  if (status === 413) return "payload_too_large";
  if (status === 422) return "validation_error";
  if (status === 429) return "rate_limited";
  if (status >= 500) return "server_error";
  return "http_error";
}

function deriveMessage(status: number, body: unknown): string {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (detail && typeof detail === "object" && !Array.isArray(detail) && "message" in detail) {
      return String((detail as { message: unknown }).message);
    }
  }
  return `HTTP ${status}`;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    credentials: "include",
    headers: authHeaders((init.headers as Record<string, string>) ?? {}),
  });
  if (!response.ok) {
    let body: unknown = null;
    try {
      body = await response.json();
    } catch {
      // some 5xx responses are plain text or empty
    }
    const retryAfterHeader = response.headers.get("Retry-After");
    const retryAfter = retryAfterHeader ? Number.parseInt(retryAfterHeader, 10) : undefined;
    throw new ApiError({
      status: response.status,
      code: deriveCode(response.status, body),
      message: deriveMessage(response.status, body),
      detail: body,
      retry_after: Number.isFinite(retryAfter) ? retryAfter : undefined,
    });
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export async function fetchWorkflows(): Promise<WorkflowRun[]> {
  return request<WorkflowRun[]>("/workflows");
}

export async function fetchWorkflow(runId: string): Promise<WorkflowRun> {
  return request<WorkflowRun>(`/workflows/${runId}`);
}

export async function createWorkflow(payload: WorkflowRequestPayload): Promise<WorkflowRun> {
  return request<WorkflowRun>("/workflows", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function submitDecision(
  runId: string,
  payload: HumanDecisionPayload,
): Promise<WorkflowRun> {
  return request<WorkflowRun>(`/workflows/${runId}/decision`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function fetchMetrics(): Promise<Metrics> {
  return request<Metrics>("/metrics");
}

export interface EvalTrendPoint {
  date: string;
  score: number;
}

export interface EvalTrends {
  days: number;
  series: Record<string, EvalTrendPoint[]>;
}

export async function fetchEvalTrends(days = 7): Promise<EvalTrends> {
  return request<EvalTrends>(`/metrics/evals?days=${encodeURIComponent(String(days))}`);
}

export interface BudgetStatus {
  code: "ok" | "budget_near_limit" | "budget_exceeded";
  tokens_used: number;
  tokens_cap: number;
  usd_used: number;
  usd_cap: number;
  percent_used: number;
}

export async function fetchBudgetStatus(): Promise<BudgetStatus> {
  return request<BudgetStatus>("/metrics/budget");
}

// Identity ------------------------------------------------------------------

export type Role = "viewer" | "member" | "reviewer" | "admin";

export interface Principal {
  organization_id: string;
  role: Role;
  principal: string;
  is_admin: boolean;
}

export async function fetchPrincipal(): Promise<Principal> {
  return request<Principal>("/auth/me");
}

// Settings: OIDC IdP --------------------------------------------------------

export interface OidcProviderOut {
  id: string;
  organization_id: string;
  issuer: string;
  client_id: string;
  audience: string | null;
  scopes: string;
  email_claim: string;
  role_claim: string | null;
  role_mapping: Record<string, string>;
  default_role: string | null;
  jit_provision: boolean;
  enabled: boolean;
  client_secret: string;
}

export interface OidcProviderIn {
  organization_id: string;
  issuer: string;
  client_id: string;
  client_secret: string;
  audience?: string | null;
  scopes?: string;
  email_claim?: string;
  role_claim?: string | null;
  role_mapping?: Record<string, string>;
  default_role?: string | null;
  jit_provision?: boolean;
  enabled?: boolean;
}

export async function fetchOidcProvider(): Promise<OidcProviderOut | null> {
  return request<OidcProviderOut | null>("/admin/sso/oidc");
}

export async function upsertOidcProvider(payload: OidcProviderIn): Promise<OidcProviderOut> {
  return request<OidcProviderOut>("/admin/sso/oidc", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

// Settings: Members ---------------------------------------------------------

export interface Member {
  id: string;
  label: string;
  role: Role;
  principal: string;
  revoked: boolean;
  created_at: string | null;
}

export async function fetchMembers(): Promise<Member[]> {
  return request<Member[]>("/admin/members");
}

// ---------------------------------------------------------------------------

export async function fetchKnowledge(): Promise<KnowledgeDocument[]> {
  return request<KnowledgeDocument[]>("/knowledge/documents");
}

export async function upsertKnowledge(
  document: Omit<KnowledgeDocument, "id" | "organization_id" | "updated_at"> & {
    source_id: string;
  },
): Promise<KnowledgeDocument> {
  return request<KnowledgeDocument>("/knowledge/documents", {
    method: "POST",
    body: JSON.stringify(document),
  });
}

export async function deleteKnowledge(sourceId: string): Promise<void> {
  await request<void>(`/knowledge/documents/${sourceId}`, { method: "DELETE" });
}

export async function previewRetrieval(
  query: string,
  workflowType: string,
): Promise<RetrievalPreview> {
  return request<RetrievalPreview>("/knowledge/retrieve", {
    method: "POST",
    body: JSON.stringify({ query, workflow_type: workflowType, limit: 5 }),
  });
}

export async function fetchConnectors(): Promise<{ connectors: ConnectorListing[] }> {
  return request<{ connectors: ConnectorListing[] }>("/connectors");
}

export async function fetchConnectorConfigs(): Promise<ConnectorConfig[]> {
  return request<ConnectorConfig[]>("/connectors/configs");
}

export async function upsertConnectorConfig(payload: {
  connector: string;
  enabled: boolean;
  config: Record<string, unknown>;
  secrets_ref?: string | null;
}): Promise<ConnectorConfig> {
  return request<ConnectorConfig>("/connectors/configs", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export async function fetchDeadLetterJobs(includeReplayed = false): Promise<DeadLetterJob[]> {
  const qs = includeReplayed ? "?include_replayed=true" : "";
  return request<DeadLetterJob[]>(`/admin/dlq${qs}`);
}

export async function replayDeadLetterJob(
  dlqId: string,
): Promise<DeadLetterReplayResponse> {
  return request<DeadLetterReplayResponse>(`/admin/dlq/${dlqId}/replay`, {
    method: "POST",
  });
}
