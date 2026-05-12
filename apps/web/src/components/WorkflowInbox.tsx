import { useMemo, useState } from "react";
import {
  CheckCircle2,
  ClipboardList,
  GitBranch,
  Quote,
  ShieldQuestion,
  Wrench,
} from "lucide-react";
import { submitDecision } from "../api";
import type { HumanDecisionPayload, WorkflowRun, WorkflowStatus } from "../types";

interface Props {
  workflows: WorkflowRun[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  onUpdate: (run: WorkflowRun) => void;
}

const STATUS_LABELS: Record<WorkflowStatus | string, string> = {
  queued: "Queued",
  running: "Running",
  waiting_for_human: "Needs review",
  completed: "Completed",
  failed: "Failed",
};

function statusKey(status: string): string {
  return status.replace(/\s+/g, "_");
}

function humanType(type: string): string {
  return type.replace(/_/g, " ");
}

function relativeTime(iso: string): string {
  const then = new Date(iso).getTime();
  const now = Date.now();
  const diff = Math.max(0, now - then);
  const minutes = Math.floor(diff / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 30) return `${days}d ago`;
  return new Date(iso).toLocaleDateString();
}

export function WorkflowInbox({ workflows, selectedId, onSelect, onUpdate }: Props) {
  const selected = useMemo(
    () => workflows.find((run) => run.id === selectedId) ?? workflows[0],
    [workflows, selectedId],
  );

  return (
    <div className="workspace-grid">
      <aside className="panel workflow-list">
        <div className="panel-heading">
          <h2>Workflow inbox</h2>
          <span>{workflows.length} active</span>
        </div>
        {workflows.length === 0 && (
          <p className="muted">No workflows yet. Submit one from "New workflow".</p>
        )}
        {workflows.map((workflow) => {
          const key = statusKey(workflow.status);
          const isSelected = workflow.id === selected?.id;
          return (
            <button
              key={workflow.id}
              className={`workflow-row status-rail ${key} ${isSelected ? "selected" : ""}`}
              onClick={() => onSelect(workflow.id)}
            >
              <div className="row-top">
                <span className="chip">{humanType(workflow.workflow_type)}</span>
                <span className={`status-pill ${key}`}>
                  {STATUS_LABELS[workflow.status] ?? workflow.status}
                </span>
              </div>
              <span className="row-title">{workflow.title}</span>
              <div className="row-meta">
                <span>{relativeTime(workflow.created_at)}</span>
              </div>
            </button>
          );
        })}
      </aside>

      <section className="panel detail-panel">
        {selected ? (
          <RunDetail run={selected} onUpdate={onUpdate} />
        ) : (
          <p className="muted">Select a workflow to inspect its run.</p>
        )}
      </section>
    </div>
  );
}

function RunDetail({ run, onUpdate }: { run: WorkflowRun; onUpdate: (run: WorkflowRun) => void }) {
  const result = run.result;
  const key = statusKey(run.status);
  const confidence = result?.confidence ?? 0;
  const confidencePct = Math.round(confidence * 100);
  const confidenceColor =
    confidence >= 0.8 ? "mint" : confidence >= 0.55 ? "amber" : "rose";

  return (
    <>
      <header className="run-hero">
        <p className="eyebrow">Agent run · {humanType(run.workflow_type)}</p>
        <h2 className="run-title">{run.title}</h2>
        <div className="run-status-row">
          <span className={`status-pill ${key}`}>
            {STATUS_LABELS[run.status] ?? run.status}
          </span>
          <span className="chip">{relativeTime(run.created_at)}</span>
          {result?.requires_human_review && (
            <span className="status-pill waiting">Human review</span>
          )}
        </div>
        {result && <p className="recommendation">{result.recommendation}</p>}
        {result && (
          <Meter
            label="Confidence"
            value={confidencePct}
            color={confidenceColor as "mint" | "amber" | "rose"}
          />
        )}
        {result && (
          <div className="kpi-strip">
            <div className="kpi">
              <span>Citations</span>
              <strong>{result.citations.length}</strong>
            </div>
            <div className="kpi">
              <span>Tool calls</span>
              <strong>{result.tool_calls.length}</strong>
            </div>
            <div className="kpi">
              <span>Steps</span>
              <strong>{run.steps.length}</strong>
            </div>
          </div>
        )}
      </header>

      <Section icon={<GitBranch size={16} />} title="Timeline" meta={`${run.steps.length} steps`}>
        <div className="timeline-vertical">
          {run.steps.map((step, idx) => {
            const stepKey = statusKey(step.status);
            return (
              <div className={`tl-step ${stepKey}`} key={`${run.id}-${step.name}-${idx}`}>
                <div className="tl-node">{idx + 1}</div>
                <div className="tl-card">
                  <strong>{step.name.replace(/_/g, " ")}</strong>
                  <p>{step.summary}</p>
                  <small>
                    {step.status}
                    {step.completed_at
                      ? ` · ${new Date(step.completed_at).toLocaleTimeString()}`
                      : ""}
                  </small>
                </div>
              </div>
            );
          })}
        </div>
      </Section>

      {result && result.citations.length > 0 && (
        <Section
          icon={<Quote size={16} />}
          title="Citations"
          meta={`${result.citations.length} sources`}
        >
          <div className="citation-list">
            {result.citations.map((citation) => {
              const score = Math.round(citation.score * 100);
              const color = score >= 70 ? "mint" : score >= 45 ? "amber" : "rose";
              return (
                <div key={citation.source_id} className="citation">
                  <strong>{citation.title}</strong>
                  <p>{citation.excerpt}</p>
                  <div className="citation-foot">
                    <Meter
                      label="Relevance"
                      value={score}
                      color={color as "mint" | "amber" | "rose"}
                      compact
                    />
                    {citation.stale && <span className="chip amber">stale</span>}
                  </div>
                </div>
              );
            })}
          </div>
        </Section>
      )}

      {result && result.tool_calls.length > 0 && (
        <Section
          icon={<Wrench size={16} />}
          title="Tool plan"
          meta={`${result.tool_calls.length} calls`}
        >
          <div className="tool-list">
            {result.tool_calls.map((call) => {
              const callKey = statusKey(call.status);
              return (
                <div key={call.request_id} className="tool-call">
                  <div className="tool-head">
                    <span className="tool-name">{call.tool_name}</span>
                    <span className={`status-pill ${callKey}`}>{call.status}</span>
                  </div>
                  <p className="muted" style={{ margin: 0 }}>{call.response_summary}</p>
                  <pre className="code-surface" data-label="arguments">
                    {JSON.stringify(call.arguments, null, 2)}
                  </pre>
                </div>
              );
            })}
          </div>
        </Section>
      )}

      {result && Object.keys(result.structured_output).length > 0 && (
        <Section icon={<ClipboardList size={16} />} title="Structured output">
          <pre className="code-surface" data-label="json">
            {JSON.stringify(result.structured_output, null, 2)}
          </pre>
        </Section>
      )}

      {run.status === "waiting_for_human" && (
        <Section icon={<ShieldQuestion size={16} />} title="Human review">
          <ReviewForm runId={run.id} onUpdate={onUpdate} />
        </Section>
      )}

      {run.status === "completed" && (
        <p className="muted" style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
          <CheckCircle2 size={14} /> Workflow finished. Audit log captured all citations and tool
          calls.
        </p>
      )}
    </>
  );
}

function Meter({
  label,
  value,
  color,
  compact = false,
}: {
  label: string;
  value: number;
  color: "mint" | "amber" | "rose";
  compact?: boolean;
}) {
  const clamped = Math.max(0, Math.min(100, value));
  return (
    <div className={`meter ${color}`} style={{ width: compact ? "70%" : "100%" }}>
      <div className="meter-bar">
        <div className="meter-fill" style={{ ["--fill" as never]: `${clamped}%` }} />
      </div>
      <div className="meter-foot">
        <span>{label}</span>
        <strong>{clamped}%</strong>
      </div>
    </div>
  );
}

const DECISIONS: { id: string; label: string }[] = [
  { id: "approve", label: "Approve" },
  { id: "needs_changes", label: "Needs changes" },
  { id: "reject", label: "Reject" },
];

function ReviewForm({
  runId,
  onUpdate,
}: {
  runId: string;
  onUpdate: (run: WorkflowRun) => void;
}) {
  const [decision, setDecision] = useState("approve");
  const [reviewer, setReviewer] = useState("");
  const [notes, setNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  return (
    <form
      className="review-form"
      onSubmit={async (event) => {
        event.preventDefault();
        if (!reviewer.trim()) {
          setError("Reviewer name is required");
          return;
        }
        setSubmitting(true);
        setError(null);
        try {
          const payload: HumanDecisionPayload = {
            decision,
            reviewer,
            notes,
          };
          const updated = await submitDecision(runId, payload);
          onUpdate(updated);
        } catch (err) {
          setError((err as Error).message);
        } finally {
          setSubmitting(false);
        }
      }}
    >
      <label>
        <span>Decision</span>
        <div className="decision-segment" role="radiogroup" aria-label="Decision">
          {DECISIONS.map((opt) => (
            <label
              key={opt.id}
              className={`${opt.id} ${decision === opt.id ? "is-active" : ""}`}
            >
              <input
                type="radio"
                name="decision"
                value={opt.id}
                checked={decision === opt.id}
                onChange={() => setDecision(opt.id)}
              />
              <span>{opt.label}</span>
            </label>
          ))}
        </div>
      </label>

      <label>
        <span>Reviewer</span>
        <input
          value={reviewer}
          onChange={(event) => setReviewer(event.target.value)}
          placeholder="kai@northstar.io"
        />
      </label>

      <label>
        <span>Notes</span>
        <textarea
          value={notes}
          onChange={(event) => setNotes(event.target.value)}
          placeholder="Add context for the audit trail"
          rows={3}
        />
      </label>

      <button type="submit" className="cta-primary" disabled={submitting}>
        {submitting ? "Submitting..." : "Submit decision"}
      </button>
      {error && <p className="error">{error}</p>}
    </form>
  );
}

function Section({
  icon,
  title,
  meta,
  children,
}: {
  icon: React.ReactNode;
  title: string;
  meta?: string;
  children: React.ReactNode;
}) {
  return (
    <div className="section">
      <div className="section-eyebrow">
        <h3 style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
          {icon}
          <span>{title}</span>
        </h3>
        <div className="rule" />
        {meta && <span>{meta}</span>}
      </div>
      {children}
    </div>
  );
}
