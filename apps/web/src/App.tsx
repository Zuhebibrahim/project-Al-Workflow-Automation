import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ApiError,
  fetchBudgetStatus,
  fetchMetrics,
  fetchWorkflows,
  type BudgetStatus,
} from "./api";
import { Layout, type ViewId } from "./components/Layout";
import { WorkflowInbox } from "./components/WorkflowInbox";
import { NewWorkflowForm } from "./components/NewWorkflowForm";
import { KnowledgeManager } from "./components/KnowledgeManager";
import { ConnectorsView } from "./components/ConnectorsView";
import { MetricsView } from "./components/MetricsView";
import { DeadLetterView } from "./components/DeadLetterView";
import { RateLimitBanner } from "./components/banners/RateLimitBanner";
import { BudgetExceededBanner } from "./components/banners/BudgetExceededBanner";
import { DevTokenWarning } from "./components/banners/DevTokenWarning";
import { toastStore } from "./hooks/useToast";
import type { Metrics, WorkflowRun } from "./types";

const REFRESH_MS = 8_000;
const BUDGET_REFRESH_MS = 30_000;

function App() {
  const [view, setView] = useState<ViewId>("inbox");
  const [workflows, setWorkflows] = useState<WorkflowRun[]>([]);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [retryAfter, setRetryAfter] = useState<number | null>(null);
  const [budget, setBudget] = useState<BudgetStatus | null>(null);
  // Best-effort: we can't read the principal role from the API directly
  // without an explicit endpoint, but the operator console has historically
  // assumed admin. The DLQ view itself is also gated server-side, so an
  // unprivileged user just sees a polite error.
  const isAdmin = true;

  const handleApiError = useCallback((err: unknown, context: string) => {
    if (err instanceof ApiError) {
      if (err.code === "rate_limited") {
        setRetryAfter(err.retryAfter ?? 30);
        toastStore.push({
          kind: "warn",
          title: "Rate limit reached",
          message: `Retry in ${err.retryAfter ?? 30}s`,
        });
      } else if (err.code === "unauthorized" || err.code === "forbidden") {
        toastStore.push({
          kind: "error",
          title: "Auth failed",
          message: err.message,
        });
      } else if (err.status >= 500) {
        toastStore.push({
          kind: "error",
          title: "Server error",
          message: `${context}: ${err.message}`,
        });
      }
      setError(`${err.code}: ${err.message}`);
      return;
    }
    setError((err as Error).message);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const [runs, m] = await Promise.all([fetchWorkflows(), fetchMetrics()]);
      setWorkflows(runs);
      setMetrics(m);
      setSelectedId((current) => current ?? runs[0]?.id ?? null);
      setError(null);
    } catch (err) {
      handleApiError(err, "refresh");
    }
  }, [handleApiError]);

  const refreshBudget = useCallback(async () => {
    try {
      setBudget(await fetchBudgetStatus());
    } catch {
      /* budget endpoint is best-effort; ignore failures so the rest of the UI keeps working */
    }
  }, []);

  useEffect(() => {
    void refresh();
    const handle = window.setInterval(() => {
      void refresh();
    }, REFRESH_MS);
    return () => window.clearInterval(handle);
  }, [refresh]);

  useEffect(() => {
    void refreshBudget();
    const handle = window.setInterval(() => {
      void refreshBudget();
    }, BUDGET_REFRESH_MS);
    return () => window.clearInterval(handle);
  }, [refreshBudget]);

  const replaceRun = useCallback((run: WorkflowRun) => {
    setWorkflows((prev) => {
      const others = prev.filter((r) => r.id !== run.id);
      return [run, ...others];
    });
  }, []);

  const content = useMemo(() => {
    switch (view) {
      case "inbox":
        return (
          <WorkflowInbox
            workflows={workflows}
            selectedId={selectedId}
            onSelect={setSelectedId}
            onUpdate={replaceRun}
          />
        );
      case "new":
        return (
          <NewWorkflowForm
            onCreated={(run) => {
              replaceRun(run);
              setSelectedId(run.id);
              setView("inbox");
              void refresh();
            }}
          />
        );
      case "knowledge":
        return <KnowledgeManager />;
      case "connectors":
        return <ConnectorsView />;
      case "metrics":
        return <MetricsView metrics={metrics} />;
      case "dlq":
        return <DeadLetterView isAdmin={isAdmin} />;
      default:
        return null;
    }
  }, [view, workflows, selectedId, replaceRun, refresh, metrics, isAdmin]);

  return (
    <Layout active={view} onChange={setView}>
      <DevTokenWarning />
      <BudgetExceededBanner status={budget} />
      <RateLimitBanner
        retryAfterSeconds={retryAfter}
        onClear={() => setRetryAfter(null)}
      />
      {error && (
        <div className="banner">
          API error: {error} <button onClick={() => void refresh()}>Retry</button>
        </div>
      )}
      {content}
    </Layout>
  );
}

export default App;
