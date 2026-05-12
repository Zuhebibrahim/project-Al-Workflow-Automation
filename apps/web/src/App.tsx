import { useCallback, useEffect, useMemo, useState } from "react";
import { fetchMetrics, fetchWorkflows } from "./api";
import { Layout, type ViewId } from "./components/Layout";
import { WorkflowInbox } from "./components/WorkflowInbox";
import { NewWorkflowForm } from "./components/NewWorkflowForm";
import { KnowledgeManager } from "./components/KnowledgeManager";
import { ConnectorsView } from "./components/ConnectorsView";
import { MetricsView } from "./components/MetricsView";
import type { Metrics, WorkflowRun } from "./types";

const REFRESH_MS = 8_000;

function App() {
  const [view, setView] = useState<ViewId>("inbox");
  const [workflows, setWorkflows] = useState<WorkflowRun[]>([]);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [runs, m] = await Promise.all([fetchWorkflows(), fetchMetrics()]);
      setWorkflows(runs);
      setMetrics(m);
      setSelectedId((current) => current ?? runs[0]?.id ?? null);
      setError(null);
    } catch (err) {
      setError((err as Error).message);
    }
  }, []);

  useEffect(() => {
    void refresh();
    const handle = window.setInterval(() => {
      void refresh();
    }, REFRESH_MS);
    return () => window.clearInterval(handle);
  }, [refresh]);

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
      default:
        return null;
    }
  }, [view, workflows, selectedId, replaceRun, refresh, metrics]);

  return (
    <Layout active={view} onChange={setView}>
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
