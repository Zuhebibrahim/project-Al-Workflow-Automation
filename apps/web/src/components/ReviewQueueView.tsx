import { useMemo, useState } from "react";
import { ShieldQuestion, Sparkles } from "lucide-react";
import { submitDecision } from "../api";
import type { HumanDecisionPayload, WorkflowRun } from "../types";

interface Props {
  workflows: WorkflowRun[];
  onUpdate: (run: WorkflowRun) => void;
}

const DECISIONS: { id: string; label: string }[] = [
  { id: "approve", label: "Approve" },
  { id: "needs_changes", label: "Needs changes" },
  { id: "reject", label: "Reject" },
];

function relativeTime(iso: string): string {
  const then = new Date(iso).getTime();
  const diff = Math.max(0, Date.now() - then);
  const minutes = Math.floor(diff / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}

export function ReviewQueueView({ workflows, onUpdate }: Props) {
  const queue = useMemo(
    () => workflows.filter((w) => w.status === "waiting_for_human"),
    [workflows],
  );

  return (
    <section className="review-queue">
      <div className="panel">
        <div className="panel-heading">
          <h2>Review queue</h2>
          <span>
            <ShieldQuestion size={16} /> {queue.length} awaiting decision
          </span>
        </div>
        <p className="muted">
          Workflows the agent paused for a human. Decisions write to the
          audit trail and unblock the run.
        </p>
      </div>

      {queue.length === 0 && (
        <div className="panel">
          <p className="muted" style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
            <Sparkles size={14} /> Nothing waiting. Take a break, you've earned it.
          </p>
        </div>
      )}

      {queue.map((run) => (
        <ReviewCard key={run.id} run={run} onUpdate={onUpdate} />
      ))}
    </section>
  );
}

function ReviewCard({
  run,
  onUpdate,
}: {
  run: WorkflowRun;
  onUpdate: (run: WorkflowRun) => void;
}) {
  const result = run.result;
  const [decision, setDecision] = useState("approve");
  const [reviewer, setReviewer] = useState("");
  const [notes, setNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  return (
    <article className="panel status-rail waiting_for_human">
      <header className="run-hero">
        <p className="eyebrow">{run.workflow_type.replace(/_/g, " ")}</p>
        <h2 className="run-title">{run.title}</h2>
        <div className="run-status-row">
          <span className="status-pill waiting_for_human">Needs review</span>
          <span className="chip">{relativeTime(run.created_at)}</span>
          {result && (
            <span className="chip">
              {Math.round((result.confidence ?? 0) * 100)}% confidence
            </span>
          )}
        </div>
        {result && <p className="recommendation">{result.recommendation}</p>}
        {result && result.citations.length > 0 && (
          <div className="kpi-strip">
            <div className="kpi">
              <span>Citations</span>
              <strong>{result.citations.length}</strong>
            </div>
            <div className="kpi">
              <span>Tool calls</span>
              <strong>{result.tool_calls.length}</strong>
            </div>
          </div>
        )}
      </header>

      {!done && (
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
              const payload: HumanDecisionPayload = { decision, reviewer, notes };
              const updated = await submitDecision(run.id, payload);
              onUpdate(updated);
              setDone(true);
            } catch (err) {
              setError((err as Error).message);
            } finally {
              setSubmitting(false);
            }
          }}
        >
          <label>
            <span>Decision</span>
            <div className="decision-segment" role="radiogroup">
              {DECISIONS.map((opt) => (
                <label
                  key={opt.id}
                  className={`${opt.id} ${decision === opt.id ? "is-active" : ""}`}
                >
                  <input
                    type="radio"
                    name={`decision-${run.id}`}
                    value={opt.id}
                    checked={decision === opt.id}
                    onChange={() => setDecision(opt.id)}
                  />
                  <span>{opt.label}</span>
                </label>
              ))}
            </div>
          </label>

          <div className="form-row">
            <label>
              <span>Reviewer</span>
              <input
                value={reviewer}
                onChange={(event) => setReviewer(event.target.value)}
                placeholder="you@northstar.io"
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

          <button type="submit" className="cta-primary" disabled={submitting}>
            {submitting ? "Submitting..." : "Submit decision"}
          </button>
          {error && <p className="error">{error}</p>}
        </form>
      )}

      {done && (
        <p className="muted">
          Submitted. The run is moving forward — refresh the inbox to see the next status.
        </p>
      )}
    </article>
  );
}
