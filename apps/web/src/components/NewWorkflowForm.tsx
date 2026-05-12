import { useState, type ReactNode } from "react";
import {
  BarChart3,
  CheckCircle2,
  FileSearch,
  Inbox,
  Rocket,
  ShieldCheck,
} from "lucide-react";
import { createWorkflow } from "../api";
import type { WorkflowRequestPayload, WorkflowRun, WorkflowType } from "../types";

interface TypeMeta {
  value: WorkflowType;
  label: string;
  description: string;
  icon: ReactNode;
}

const WORKFLOW_TYPES: TypeMeta[] = [
  {
    value: "ticket_triage",
    label: "Ticket triage",
    description: "Route a customer ticket to the right queue with citations and a drafted reply.",
    icon: <Inbox size={18} />,
  },
  {
    value: "document_analysis",
    label: "Document analysis",
    description: "Extract structured fields and risk flags from a document submission.",
    icon: <FileSearch size={18} />,
  },
  {
    value: "reporting",
    label: "Reporting",
    description: "Generate an executive summary from supplied automation metrics.",
    icon: <BarChart3 size={18} />,
  },
  {
    value: "approval",
    label: "Approval",
    description: "Apply policy heuristics to an approval request and route for review.",
    icon: <ShieldCheck size={18} />,
  },
];

interface Props {
  onCreated: (run: WorkflowRun) => void;
}

export function NewWorkflowForm({ onCreated }: Props) {
  const [workflowType, setWorkflowType] = useState<WorkflowType>("ticket_triage");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [priority, setPriority] = useState("medium");
  const [extra, setExtra] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  return (
    <form
      className="panel new-workflow"
      onSubmit={async (event) => {
        event.preventDefault();
        setSubmitting(true);
        setError(null);
        try {
          let payload: Record<string, unknown> | undefined;
          if (extra.trim()) {
            try {
              payload = JSON.parse(extra);
            } catch {
              throw new Error("Payload must be valid JSON");
            }
          }
          const body: WorkflowRequestPayload = {
            workflow_type: workflowType,
            title,
            description,
            priority,
            payload,
          };
          const run = await createWorkflow(body);
          onCreated(run);
          setTitle("");
          setDescription("");
          setExtra("");
        } catch (err) {
          setError((err as Error).message);
        } finally {
          setSubmitting(false);
        }
      }}
    >
      <header className="panel-heading">
        <h2>Submit a workflow</h2>
        <span>
          <Rocket size={16} /> Retrieval, reasoning, and review gates.
        </span>
      </header>

      <div className="section-eyebrow">
        <h3>Choose a workflow type</h3>
        <div className="rule" />
        <span>{WORKFLOW_TYPES.length} options</span>
      </div>

      <div className="workflow-types">
        {WORKFLOW_TYPES.map((type) => {
          const selected = workflowType === type.value;
          return (
            <button
              type="button"
              key={type.value}
              className={`workflow-type-card ${selected ? "selected" : ""}`}
              onClick={() => setWorkflowType(type.value)}
              aria-pressed={selected}
            >
              <div className="type-head">
                <span className="type-icon">{type.icon}</span>
                {selected && (
                  <span className="status-pill accent">
                    <CheckCircle2 size={12} />
                    Selected
                  </span>
                )}
              </div>
              <strong>{type.label}</strong>
              <p>{type.description}</p>
            </button>
          );
        })}
      </div>

      <div className="section-eyebrow">
        <h3>Brief the agent</h3>
        <div className="rule" />
        <span>What the model will retrieve against</span>
      </div>

      <label>
        <span>Title</span>
        <input
          value={title}
          required
          onChange={(event) => setTitle(event.target.value)}
          placeholder="Short label for the run"
        />
      </label>

      <label>
        <span>Description</span>
        <textarea
          value={description}
          required
          rows={5}
          onChange={(event) => setDescription(event.target.value)}
          placeholder="Free-text description; the agent will retrieve citations to ground its response."
        />
      </label>

      <div className="form-row">
        <label>
          <span>Priority</span>
          <select value={priority} onChange={(event) => setPriority(event.target.value)}>
            <option value="low">Low</option>
            <option value="medium">Medium</option>
            <option value="high">High</option>
          </select>
        </label>
        <label>
          <span>Payload (JSON, optional)</span>
          <input
            value={extra}
            onChange={(event) => setExtra(event.target.value)}
            placeholder='{"ticket_id": "TCK-2026"}'
          />
        </label>
      </div>

      <button type="submit" className="cta-primary" disabled={submitting}>
        <Rocket size={16} />
        {submitting ? "Submitting..." : "Submit workflow"}
      </button>
      {error && <p className="error">{error}</p>}
    </form>
  );
}
