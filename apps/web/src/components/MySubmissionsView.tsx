import { useMemo } from "react";
import { Inbox } from "lucide-react";
import type { Principal } from "../api";
import type { WorkflowRun } from "../types";

interface Props {
  workflows: WorkflowRun[];
  principal: Principal | null;
}

const STATUS_LABELS: Record<string, string> = {
  queued: "Queued",
  running: "Running",
  waiting_for_human: "Needs review",
  completed: "Completed",
  failed: "Failed",
};

function statusKey(status: string): string {
  return status.replace(/\s+/g, "_");
}

function relativeTime(iso: string): string {
  const diff = Math.max(0, Date.now() - new Date(iso).getTime());
  const m = Math.floor(diff / 60_000);
  if (m < 1) return "just now";
  if (m < 60) return `${m}m ago`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h ago`;
  return `${Math.floor(h / 24)}d ago`;
}

export function MySubmissionsView({ workflows, principal }: Props) {
  const mine = useMemo(() => {
    if (!principal) return [];
    return workflows.filter((w) => w.created_by === principal.principal);
  }, [workflows, principal]);

  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const run of mine) c[run.status] = (c[run.status] ?? 0) + 1;
    return c;
  }, [mine]);

  return (
    <section className="my-submissions">
      <div className="panel">
        <div className="panel-heading">
          <h2>My submissions</h2>
          <span>
            <Inbox size={16} /> {mine.length} total
          </span>
        </div>
        <p className="muted">
          Workflows you've submitted. The agent processes them in the background and
          surfaces a "Needs review" pill when something needs your attention.
        </p>
        <div className="kpi-strip">
          {(["queued", "running", "waiting_for_human", "completed", "failed"] as const).map(
            (st) => (
              <div className="kpi" key={st}>
                <span>{STATUS_LABELS[st] ?? st}</span>
                <strong>{counts[st] ?? 0}</strong>
              </div>
            ),
          )}
        </div>
      </div>

      <div className="panel" style={{ display: "grid", gap: 10 }}>
        {mine.length === 0 && (
          <p className="muted">
            {principal
              ? "Nothing yet. Head to \"New workflow\" to submit your first run."
              : "Sign in to see your submissions."}
          </p>
        )}
        {mine.map((run) => {
          const key = statusKey(run.status);
          return (
            <article
              key={run.id}
              className={`submission-row status-rail ${key}`}
            >
              <div className="row-top">
                <span className="chip">{run.workflow_type.replace(/_/g, " ")}</span>
                <span className={`status-pill ${key}`}>
                  {STATUS_LABELS[run.status] ?? run.status}
                </span>
              </div>
              <span className="row-title">{run.title}</span>
              <div className="row-meta">
                <span>{relativeTime(run.created_at)}</span>
                {run.result && (
                  <span className="chip">
                    {Math.round((run.result.confidence ?? 0) * 100)}% confidence
                  </span>
                )}
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}
