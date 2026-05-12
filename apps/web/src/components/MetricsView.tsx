import { useEffect, useState, type ReactNode } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Gauge,
  ShieldCheck,
  Sparkles,
  Workflow,
} from "lucide-react";
import { ApiError, fetchEvalTrends, type EvalTrendPoint, type EvalTrends } from "../api";
import type { Metrics } from "../types";

interface Props {
  metrics: Metrics | null;
}

const TREND_METRICS: { key: string; label: string; color: string }[] = [
  { key: "groundedness", label: "Groundedness", color: "#7c3aed" },
  { key: "harmlessness", label: "Harmlessness", color: "#16a34a" },
  { key: "policy_compliance", label: "Policy", color: "#0284c7" },
];

export function MetricsView({ metrics }: Props) {
  const [trends, setTrends] = useState<EvalTrends | null>(null);
  const [trendsError, setTrendsError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchEvalTrends(7)
      .then((data) => {
        if (!cancelled) setTrends(data);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        const msg = err instanceof ApiError ? err.message : "Failed to load trends";
        setTrendsError(msg);
      });
    return () => {
      cancelled = true;
    };
  }, []);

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
        <div className="panel-header">
          <Sparkles size={18} />
          <h2>Quality (last 7 days)</h2>
        </div>
        {trendsError ? (
          <p className="muted">No trend data yet ({trendsError}).</p>
        ) : trends ? (
          <div className="trend-grid">
            {TREND_METRICS.map((metric) => (
              <SparklineCard
                key={metric.key}
                label={metric.label}
                color={metric.color}
                points={trends.series[metric.key] ?? []}
              />
            ))}
          </div>
        ) : (
          <p className="muted">Loading nightly judge trends...</p>
        )}
        <p className="muted" style={{ marginTop: 12 }}>
          Sourced from the nightly RAG-as-judge job. Scores are in [0, 1]; flat zero
          means the nightly workflow has not yet run for this organization.
        </p>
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

function SparklineCard({
  label,
  color,
  points,
}: {
  label: string;
  color: string;
  points: EvalTrendPoint[];
}) {
  const latest = points.length ? points[points.length - 1].score : null;
  const safePoints = points.length ? points : [{ date: "", score: 0 }];
  return (
    <div className="trend-card">
      <div className="trend-header">
        <span>{label}</span>
        <strong>{latest === null ? "—" : latest.toFixed(2)}</strong>
      </div>
      <Sparkline points={safePoints} color={color} />
    </div>
  );
}

function Sparkline({ points, color }: { points: EvalTrendPoint[]; color: string }) {
  const w = 180;
  const h = 40;
  const xs = points.map((_, i) =>
    points.length === 1 ? w / 2 : (i * w) / (points.length - 1),
  );
  const ys = points.map((p) => h - p.score * h);
  const path = xs
    .map((x, i) => `${i === 0 ? "M" : "L"}${x.toFixed(1)},${ys[i].toFixed(1)}`)
    .join(" ");
  const fillPath = `${path} L${w},${h} L0,${h} Z`;
  return (
    <svg
      className="sparkline"
      viewBox={`0 0 ${w} ${h}`}
      preserveAspectRatio="none"
      aria-hidden
    >
      <path d={fillPath} fill={color} fillOpacity={0.12} />
      <path d={path} stroke={color} strokeWidth={1.5} fill="none" />
    </svg>
  );
}
