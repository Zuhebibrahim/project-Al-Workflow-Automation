import { useMemo, useState } from "react";
import { CheckCircle2, ClipboardList, GitBranch, Layers, Quote, ShieldQuestion, Wrench } from "lucide-react";
import { submitDecision } from "../api";
import type { HumanDecisionPayload, WorkflowRun } from "../types";

interface Props {
  workflows: WorkflowRun[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  onUpdate: (run: WorkflowRun) => void;
}

const STATUS_LABELS: Record<string, string> = {
  queued: "Queued",
  running: "Running",
  waiting_for_human: "Needs review",
  completed: "Completed",
  failed: "Failed",
};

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
        {workflows.length === 0 && <p className="muted">No workflows yet. Submit one from "New workflow".</p>}
        {workflows.map((workflow) => (
          <button
            key={workflow.id}
            className={`workflow-row ${workflow.id === selected?.id ? "selected" : ""}`}
            onClick={() => onSelect(workflow.id)}
          >
            <span className="workflow-type">{workflow.workflow_type.replace(/_/g, " ")}</span>
            <strong>{workflow.title}</strong>
            <small>
              {STATUS_LABELS[workflow.status] ?? workflow.status}
              {" "}
              · {new Date(workflow.created_at).toLocaleString()}
            </small>
          </button>
        ))}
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
  return (
    <>
      <div className="panel-heading">
        <h2>Agent run</h2>
        <span>{STATUS_LABELS[run.status] ?? run.status}</span>
      </div>
      <h3>{run.title}</h3>
      {result && <p className="recommendation">{result.recommendation}</p>}
      {result && (
        <p className="muted">
          <strong>Confidence:</strong> {Math.round((result.confidence ?? 0) * 100)}% ·
          <strong> Sources:</strong> {result.citations.length} ·
          <strong> Tool calls:</strong> {result.tool_calls.length}
        </p>
      )}

      <Section icon={<GitBranch size={16} />} title="Timeline">
        <div className="timeline">
          {run.steps.map((step, idx) => (
            <div className="timeline-item" key={`${run.id}-${step.name}-${idx}`}>
              <Layers size={16} />
              <div>
                <strong>{step.name.replace(/_/g, " ")}</strong>
                <p>{step.summary}</p>
                <small>
                  {step.status}
                  {step.completed_at ? ` · ${new Date(step.completed_at).toLocaleTimeString()}` : ""}
                </small>
              </div>
            </div>
          ))}
        </div>
      </Section>

      {result && result.citations.length > 0 && (
        <Section icon={<Quote size={16} />} title="Citations">
          <div className="citation-list">
            {result.citations.map((citation) => (
              <div key={citation.source_id} className="citation">
                <strong>{citation.title}</strong>
                <p>{citation.excerpt}</p>
                <small>
                  Score {(citation.score * 100).toFixed(0)}%
                  {citation.stale ? " · stale" : ""}
                </small>
              </div>
            ))}
          </div>
        </Section>
      )}

      {result && result.tool_calls.length > 0 && (
        <Section icon={<Wrench size={16} />} title="Tool plan">
          <div className="tool-list">
            {result.tool_calls.map((call) => (
              <div key={call.request_id} className="tool-call">
                <div>
                  <strong>{call.tool_name}</strong>
                  <small> · {call.status}</small>
                </div>
                <p>{call.response_summary}</p>
                <pre>{JSON.stringify(call.arguments, null, 2)}</pre>
              </div>
            ))}
          </div>
        </Section>
      )}

      {result && Object.keys(result.structured_output).length > 0 && (
        <Section icon={<ClipboardList size={16} />} title="Structured output">
          <pre>{JSON.stringify(result.structured_output, null, 2)}</pre>
        </Section>
      )}

      {run.status === "waiting_for_human" && (
        <Section icon={<ShieldQuestion size={16} />} title="Human review">
          <ReviewForm runId={run.id} onUpdate={onUpdate} />
        </Section>
      )}

      {run.status === "completed" && (
        <p className="muted">
          <CheckCircle2 size={14} /> Workflow finished. Audit log captured all citations and tool
          calls.
        </p>
      )}
    </>
  );
}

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
      <div className="form-row">
        <label>
          <span>Decision</span>
          <select value={decision} onChange={(event) => setDecision(event.target.value)}>
            <option value="approve">Approve</option>
            <option value="reject">Reject</option>
            <option value="needs_changes">Needs changes</option>
          </select>
        </label>
        <label>
          <span>Reviewer</span>
          <input
            value={reviewer}
            onChange={(event) => setReviewer(event.target.value)}
            placeholder="kai@northstar.io"
          />
        </label>
      </div>
      <label>
        <span>Notes</span>
        <textarea
          value={notes}
          onChange={(event) => setNotes(event.target.value)}
          placeholder="Add context for the audit trail"
          rows={3}
        />
      </label>
      <button type="submit" disabled={submitting}>
        {submitting ? "Submitting..." : "Submit decision"}
      </button>
      {error && <p className="error">{error}</p>}
    </form>
  );
}

function Section({
  icon,
  title,
  children,
}: {
  icon: React.ReactNode;
  title: string;
  children: React.ReactNode;
}) {
  return (
    <div className="section">
      <h4>
        {icon} <span>{title}</span>
      </h4>
      {children}
    </div>
  );
}
