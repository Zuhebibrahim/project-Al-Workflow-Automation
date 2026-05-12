import type {
  ConnectorConfig,
  ConnectorListing,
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

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: authHeaders((init.headers as Record<string, string>) ?? {}),
  });
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      detail = body.detail ?? JSON.stringify(body);
    } catch {
      // ignore parse errors
    }
    throw new Error(`${response.status} ${detail}`);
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
