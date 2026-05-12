export type WorkflowType = "ticket_triage" | "document_analysis" | "reporting" | "approval";
export type WorkflowStatus = "queued" | "running" | "waiting_for_human" | "completed" | "failed";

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
  completed_at?: string;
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
  workflow_type: WorkflowType;
  status: WorkflowStatus;
  title: string;
  created_at: string;
  updated_at: string;
  steps: AgentStep[];
  result?: WorkflowResult;
}

export interface Metrics {
  workflow_volume: number;
  automation_rate: number;
  human_review_rate: number;
  p95_latency_seconds: number;
  citation_faithfulness: number;
  tool_error_rate: number;
  eval_score: number;
}
