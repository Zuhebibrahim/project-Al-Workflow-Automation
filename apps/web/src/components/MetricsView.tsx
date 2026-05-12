import type { ReactNode } from "react";
import { Activity, AlertTriangle, CheckCircle2, Clock, Gauge, ShieldCheck, Workflow } from "lucide-react";
import type { Metrics } from "../types";

interface Props {
  metrics: Metrics | null;
}

export function MetricsView({ metrics }: Props) {
  if (!metrics) {
    return <div className="panel"><h2>Reliability</h2><p>Loading metrics...</p></div>;
  }
  return (
    <div className="metrics-view">
      <div className="metric-grid">
        <MetricCard icon={<Workflow />} label="Workflow volume" value={metrics.workflow_volume.toString()} />
        <MetricCard icon={<Gauge />} label="Automation rate" value={`${metrics.automation_rate}%`} />
        <MetricCard icon={<CheckCircle2 />} label="Eval / confidence" value={`${metrics.eval_score}%`} />
        <MetricCard icon={<ShieldCheck />} label="Citation grounding" value={`${metrics.citation_faithfulness}%`} />
        <MetricCard icon={<Clock />} label="Latency p95" value={`${metrics.p95_latency_seconds.toFixed(1)}s`} />
        <MetricCard icon={<Activity />} label="Human review rate" value={`${metrics.human_review_rate}%`} />
        <MetricCard icon={<AlertTriangle />} label="Failure rate" value={`${metrics.failure_rate}%`} />
        <MetricCard icon={<Activity />} label="Queue backlog" value={metrics.queue_backlog.toString()} />
      </div>
      <div className="panel" style={{ marginTop: 18 }}>
        <h2>Reliability narrative</h2>
        <p className="muted">
          Metrics are computed in real time from the workflow store and queue. Use them to monitor
          regression in automation rate, latency, citation grounding, and human review load. Hook
          OpenTelemetry into the API to forward these to Datadog, CloudWatch, or your preferred SaaS.
        </p>
      </div>
    </div>
  );
}

function MetricCard({ icon, label, value }: { icon: ReactNode; label: string; value: string }) {
  return (
    <div className="metric-card">
      {icon}
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}
