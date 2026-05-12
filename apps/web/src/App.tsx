import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import {
  Activity,
  Boxes,
  CheckCircle2,
  Gauge,
  GitBranch,
  LockKeyhole,
  SearchCheck,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { fetchMetrics, fetchWorkflows } from "./api";
import type { Metrics, WorkflowRun } from "./types";

const fallbackWorkflows: WorkflowRun[] = [
  {
    id: "demo-ticket",
    workflow_type: "ticket_triage",
    status: "waiting_for_human",
    title: "Urgent billing incident from enterprise customer",
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
    steps: [
      { name: "intake", status: "completed", summary: "Normalized ticket payload.", started_at: new Date().toISOString() },
      { name: "retrieval", status: "completed", summary: "Retrieved routing and billing policy sources.", started_at: new Date().toISOString() },
      { name: "tool_planning", status: "completed", summary: "Prepared route and draft response tool calls.", started_at: new Date().toISOString() },
    ],
    result: {
      recommendation: "Route to revenue_operations as high priority.",
      summary: "Billing renewal failures require Revenue Operations with support escalation.",
      confidence: 0.82,
      requires_human_review: true,
      citations: [],
      tool_calls: [],
      structured_output: { queue: "revenue_operations", priority: "high" },
    },
  },
];

const fallbackMetrics: Metrics = {
  workflow_volume: 4,
  automation_rate: 57,
  human_review_rate: 43,
  p95_latency_seconds: 18,
  citation_faithfulness: 92,
  tool_error_rate: 1.8,
  eval_score: 86,
};

function App() {
  const [workflows, setWorkflows] = useState<WorkflowRun[]>(fallbackWorkflows);
  const [metrics, setMetrics] = useState<Metrics>(fallbackMetrics);
  const [selectedId, setSelectedId] = useState(fallbackWorkflows[0].id);

  useEffect(() => {
    void Promise.all([fetchWorkflows(), fetchMetrics()])
      .then(([workflowData, metricData]) => {
        setWorkflows(workflowData);
        setMetrics(metricData);
        setSelectedId(workflowData[0]?.id ?? fallbackWorkflows[0].id);
      })
      .catch(() => {
        setWorkflows(fallbackWorkflows);
        setMetrics(fallbackMetrics);
      });
  }, []);

  const selected = useMemo(
    () => workflows.find((workflow) => workflow.id === selectedId) ?? workflows[0],
    [selectedId, workflows],
  );

  return (
    <main className="app-shell">
      <section className="hero-panel">
        <div>
          <p className="eyebrow">Northstar Claims Group</p>
          <h1>AI workflow command center for enterprise operations.</h1>
          <p className="hero-copy">
            Embedded agents retrieve trusted company knowledge, plan tool calls, and keep humans in
            control for high-risk work.
          </p>
        </div>
        <div className="hero-card">
          <Sparkles size={22} />
          <span>FDE pilot</span>
          <strong>4 workflow demos</strong>
        </div>
      </section>

      <section className="metric-grid">
        <Metric icon={<Activity />} label="Workflow volume" value={metrics.workflow_volume.toString()} />
        <Metric icon={<Gauge />} label="Automation rate" value={`${metrics.automation_rate}%`} />
        <Metric icon={<ShieldCheck />} label="Citation faithfulness" value={`${metrics.citation_faithfulness}%`} />
        <Metric icon={<CheckCircle2 />} label="Eval score" value={`${metrics.eval_score}%`} />
      </section>

      <section className="workspace-grid">
        <aside className="panel workflow-list">
          <div className="panel-heading">
            <h2>Workflow Inbox</h2>
            <span>{workflows.length} active</span>
          </div>
          {workflows.map((workflow) => (
            <button
              className={`workflow-row ${workflow.id === selected?.id ? "selected" : ""}`}
              key={workflow.id}
              onClick={() => setSelectedId(workflow.id)}
            >
              <span className="workflow-type">{workflow.workflow_type.replace("_", " ")}</span>
              <strong>{workflow.title}</strong>
              <small>{workflow.status.replace(/_/g, " ")}</small>
            </button>
          ))}
        </aside>

        <section className="panel detail-panel">
          <div className="panel-heading">
            <h2>Agent Run Detail</h2>
            <span>{selected?.status.replace(/_/g, " ")}</span>
          </div>
          <h3>{selected?.title}</h3>
          <p className="recommendation">{selected?.result?.recommendation}</p>
          <div className="timeline">
            {selected?.steps.map((step) => (
              <div className="timeline-item" key={`${selected.id}-${step.name}`}>
                <GitBranch size={16} />
                <div>
                  <strong>{step.name.replace("_", " ")}</strong>
                  <p>{step.summary}</p>
                </div>
              </div>
            ))}
          </div>
        </section>

        <aside className="panel stack-panel">
          <h2>Platform Primitives</h2>
          <Primitive icon={<SearchCheck />} title="RAG with citations" copy="Evidence-first retrieval, source metadata, stale document warnings." />
          <Primitive icon={<Boxes />} title="Reusable skills" copy="Classification, extraction, policy checks, summaries, and report writing." />
          <Primitive icon={<LockKeyhole />} title="Human gates" copy="Approval thresholds for risky tool calls and customer-visible actions." />
        </aside>
      </section>
    </main>
  );
}

function Metric({ icon, label, value }: { icon: ReactNode; label: string; value: string }) {
  return (
    <div className="metric-card">
      {icon}
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function Primitive({ icon, title, copy }: { icon: ReactNode; title: string; copy: string }) {
  return (
    <div className="primitive">
      {icon}
      <div>
        <strong>{title}</strong>
        <p>{copy}</p>
      </div>
    </div>
  );
}

export default App;
