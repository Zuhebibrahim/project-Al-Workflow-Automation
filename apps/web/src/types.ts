export type WorkflowType =
  | "ticket_triage"
  | "document_analysis"
  | "reporting"
  | "approval";

export type WorkflowStatus =
  | "queued"
  | "running"
  | "waiting_for_human"
  | "completed"
  | "failed";

export interface Citation {
  source_id: string;
  title: string;
  excerpt: string;
  score: number;
  stale: boolean;
}

export interface ToolCall {
  tool_name: string;
  request_id: string;
  status: string;
  arguments: Record<string, unknown>;
  response_summary: string;
}

export interface AgentStep {
  name: string;
  status: string;
  summary: string;
  started_at: string;
  completed_at?: string | null;
}

export interface WorkflowResult {
  recommendation: string;
  summary: string;
  confidence: number;
  requires_human_review: boolean;
  citations: Citation[];
  tool_calls: ToolCall[];
  structured_output: Record<string, unknown>;
}

export interface WorkflowRun {
  id: string;
  organization_id: string;
  workflow_type: WorkflowType;
  status: WorkflowStatus;
  title: string;
  created_by?: string | null;
  created_at: string;
  updated_at: string;
  steps: AgentStep[];
  result?: WorkflowResult | null;
  error_message?: string | null;
}

export interface Metrics {
  workflow_volume: number;
  automation_rate: number;
  human_review_rate: number;
  failure_rate: number;
  p95_latency_seconds: number;
  avg_latency_seconds: number;
  citation_faithfulness: number;
  tool_error_rate: number;
  eval_score: number;
  queue_backlog: number;
}

export interface KnowledgeDocument {
  id: string;
  organization_id: string;
  source_id: string;
  title: string;
  body: string;
  source_system: string;
  tags: string[];
  acl_roles: string[];
  updated_at: string;
}

export interface ConnectorListing {
  name: string;
  requires_approval: boolean;
}

export interface ConnectorConfig {
  id: string;
  organization_id: string;
  connector: string;
  enabled: boolean;
  config: Record<string, unknown>;
  secrets_ref?: string | null;
  updated_at: string;
}

export interface RetrievalPreview {
  citations: Citation[];
}

export interface WorkflowRequestPayload {
  workflow_type: WorkflowType;
  title: string;
  description: string;
  priority?: string;
  source_system?: string;
  payload?: Record<string, unknown>;
  idempotency_key?: string;
}

export interface HumanDecisionPayload {
  decision: string;
  reviewer: string;
  notes?: string;
  override_reason?: string;
}

export interface DeadLetterJob {
  id: string;
  job_id: string;
  organization_id: string;
  run_id: string;
  queue: string;
  attempts: number;
  last_error: string | null;
  dead_lettered_at: string;
  replayed_at: string | null;
  replayed_by: string | null;
}

export interface DeadLetterReplayResponse {
  id: string;
  run_id: string;
  status: string;
  replayed_at: string;
  replayed_by: string;
}
