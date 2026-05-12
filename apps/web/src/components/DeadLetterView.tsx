import { useCallback, useEffect, useState } from "react";
import { AlertOctagon, RotateCcw } from "lucide-react";
import { ApiError, fetchDeadLetterJobs, replayDeadLetterJob } from "../api";
import type { DeadLetterJob } from "../types";

interface Props {
  isAdmin: boolean;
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

export function DeadLetterView({ isAdmin }: Props) {
  const [rows, setRows] = useState<DeadLetterJob[]>([]);
  const [includeReplayed, setIncludeReplayed] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const data = await fetchDeadLetterJobs(includeReplayed);
      setRows(data);
      setError(null);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? `${err.code}: ${err.message}`
          : (err as Error).message,
      );
    }
  }, [includeReplayed]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const onReplay = useCallback(
    async (id: string) => {
      if (!isAdmin) return;
      if (!window.confirm("Replay this job? Side effects may re-execute.")) {
        return;
      }
      setBusyId(id);
      try {
        await replayDeadLetterJob(id);
        await refresh();
      } catch (err) {
        setError(
          err instanceof ApiError
            ? `${err.code}: ${err.message}`
            : (err as Error).message,
        );
      } finally {
        setBusyId(null);
      }
    },
    [isAdmin, refresh],
  );

  const pending = rows.filter((r) => !r.replayed_at).length;

  return (
    <section className="dlq-view panel">
      <header className="dlq-action-bar">
        <div className="dlq-heading">
          <AlertOctagon size={20} />
          <h2>Dead-letter queue</h2>
          <span className={`status-pill ${pending > 0 ? "failed" : "completed"}`}>
            {pending} pending
          </span>
          <span className="dlq-count">{rows.length} total</span>
        </div>
        <label className="dlq-filter">
          <input
            type="checkbox"
            checked={includeReplayed}
            onChange={(event) => setIncludeReplayed(event.target.checked)}
          />
          Show replayed
        </label>
      </header>

      {!isAdmin && (
        <p className="global-banner">
          You need the <strong>admin</strong> role to replay jobs from the DLQ.
        </p>
      )}
      {error && <p className="global-banner danger">{error}</p>}

      {rows.length === 0 ? (
        <p className="muted">No dead-lettered jobs.</p>
      ) : (
        <div className="dlq-list">
          {rows.map((row) => {
            const replayed = Boolean(row.replayed_at);
            const railClass = replayed ? "replayed" : "failed";
            return (
              <article
                key={row.id}
                className={`dlq-card status-rail ${railClass} ${replayed ? "replayed" : ""}`}
              >
                <div className="dlq-head">
                  <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
                    <span className="dlq-runid">{row.run_id}</span>
                    {replayed ? (
                      <span className="status-pill replayed">
                        Replayed by {row.replayed_by ?? "?"}
                      </span>
                    ) : (
                      <span className="status-pill failed">Pending</span>
                    )}
                  </div>
                  <button
                    disabled={!isAdmin || replayed || busyId === row.id}
                    onClick={() => void onReplay(row.id)}
                  >
                    <RotateCcw size={14} />
                    <span>{busyId === row.id ? "Replaying…" : "Replay"}</span>
                  </button>
                </div>
                <div className="dlq-meta">
                  <span className="chip">attempts {row.attempts}</span>
                  <span>dead-lettered {relativeTime(row.dead_lettered_at)}</span>
                  <span title={row.dead_lettered_at} className="muted">
                    {new Date(row.dead_lettered_at).toLocaleString()}
                  </span>
                  <span className="chip">queue {row.queue}</span>
                </div>
                {row.last_error && (
                  <details>
                    <summary>Last error</summary>
                    <pre className="code-surface" data-label="stderr">{row.last_error}</pre>
                  </details>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
