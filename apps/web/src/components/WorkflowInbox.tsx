import { useMemo, useState, type ReactNode } from "react";
import { CheckCircle2 } from "lucide-react";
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
          <h2>Inbox</h2>
          <span>{workflows.length}</span>
        </div>
        {workflows.length === 0 && (
          <p className="muted">Nothing yet. Open New.</p>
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
        <p className="eyebrow">{humanType(run.workflow_type)}</p>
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
              <span>Tools</span>
              <strong>{result.tool_calls.length}</strong>
            </div>
            <div className="kpi">
              <span>Steps</span>
              <strong>{run.steps.length}</strong>
            </div>
          </div>
        )}
      </header>

      <CollapsibleSection title="Timeline" meta={`${run.steps.length}`} defaultOpen>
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
                      ? ` ${new Date(step.completed_at).toLocaleTimeString()}`
                      : ""}
                  </small>
                </div>
              </div>
            );
          })}
        </div>
      </CollapsibleSection>

      {result && result.citations.length > 0 && (
        <CollapsibleSection title="Citations" meta={`${result.citations.length}`}>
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
        </CollapsibleSection>
      )}

      {result && result.tool_calls.length > 0 && (
        <CollapsibleSection title="Tools" meta={`${result.tool_calls.length}`}>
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
                  <pre className="code-surface" data-label="args">
                    {JSON.stringify(call.arguments, null, 2)}
                  </pre>
                </div>
              );
            })}
          </div>
        </CollapsibleSection>
      )}

      {result && Object.keys(result.structured_output).length > 0 && (
        <CollapsibleSection title="Output">
          <pre className="code-surface" data-label="json">
            {JSON.stringify(result.structured_output, null, 2)}
          </pre>
        </CollapsibleSection>
      )}

      {run.status === "waiting_for_human" && (
        <CollapsibleSection title="Review" defaultOpen>
          <ReviewForm runId={run.id} onUpdate={onUpdate} />
        </CollapsibleSection>
      )}

      {run.status === "completed" && (
        <p className="muted" style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
          <CheckCircle2 size={14} /> Done.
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

function CollapsibleSection({
  title,
  meta,
  defaultOpen = false,
  children,
}: {
  title: string;
  meta?: string;
  defaultOpen?: boolean;
  children: ReactNode;
}) {
  return (
    <details className="collapsible-section" open={defaultOpen}>
      <summary>
        <span>{title}</span>
        {meta ? <span className="muted" style={{ fontSize: "0.82rem", fontWeight: 500 }}>{meta}</span> : null}
      </summary>
      <div className="collapsible-body">{children}</div>
    </details>
  );
}
