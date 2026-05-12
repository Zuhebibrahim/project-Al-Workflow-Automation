import { useCallback, useEffect, useState } from "react";
import { AlertOctagon, RotateCcw } from "lucide-react";
import { ApiError, fetchDeadLetterJobs, replayDeadLetterJob } from "../api";
import type { DeadLetterJob } from "../types";

interface Props {
  isAdmin: boolean;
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

  return (
    <section className="dlq-view">
      <header className="dlq-header">
        <div className="dlq-heading">
          <AlertOctagon size={20} />
          <h2>Dead-letter queue</h2>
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
        <p className="banner">
          You need the <strong>admin</strong> role to replay jobs from the DLQ.
        </p>
      )}
      {error && <p className="banner error">{error}</p>}

      {rows.length === 0 ? (
        <p className="muted">No dead-lettered jobs.</p>
      ) : (
        <table className="dlq-table">
          <thead>
            <tr>
              <th>Run</th>
              <th>Attempts</th>
              <th>Dead-lettered</th>
              <th>Last error</th>
              <th>Status</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const replayed = Boolean(row.replayed_at);
              return (
                <tr key={row.id} className={replayed ? "replayed" : ""}>
                  <td>
                    <code>{row.run_id}</code>
                  </td>
                  <td>{row.attempts}</td>
                  <td title={row.dead_lettered_at}>
                    {new Date(row.dead_lettered_at).toLocaleString()}
                  </td>
                  <td className="error-cell" title={row.last_error ?? undefined}>
                    {row.last_error ?? "—"}
                  </td>
                  <td>
                    {replayed ? (
                      <span className="badge">
                        replayed by {row.replayed_by ?? "?"}
                      </span>
                    ) : (
                      <span className="badge danger">pending</span>
                    )}
                  </td>
                  <td>
                    <button
                      disabled={!isAdmin || replayed || busyId === row.id}
                      onClick={() => void onReplay(row.id)}
                    >
                      <RotateCcw size={14} />
                      <span>{busyId === row.id ? "Replaying…" : "Replay"}</span>
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </section>
  );
}
