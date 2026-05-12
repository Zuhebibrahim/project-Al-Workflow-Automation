import { useEffect, useState, type ReactNode } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Gauge,
  ShieldCheck,
  Workflow,
} from "lucide-react";
import { ApiError, fetchEvalTrends, type EvalTrendPoint, type EvalTrends } from "../api";
import type { Metrics } from "../types";

interface Props {
  metrics: Metrics | null;
}

const TREND_METRICS: { key: string; label: string; tone: "mint" | "amber" | "rose"; color: string }[] = [
  { key: "groundedness", label: "Grounded", tone: "mint", color: "var(--mint)" },
  { key: "harmlessness", label: "Safe", tone: "amber", color: "var(--amber)" },
  { key: "policy_compliance", label: "Policy", tone: "rose", color: "var(--rose)" },
];

type MetricsTab = "ops" | "quality";

export function MetricsView({ metrics }: Props) {
  const [tab, setTab] = useState<MetricsTab>("ops");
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
        const msg = err instanceof ApiError ? err.message : "Load failed";
        setTrendsError(msg);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (!metrics) {
    return (
      <div className="panel">
        <h2>Metrics</h2>
        <p className="muted">Loading</p>
      </div>
    );
  }

  return (
    <div className="metrics-view">
      <div className="knowledge-subnav" role="tablist" aria-label="Metrics">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "ops"}
          className={`tab ${tab === "ops" ? "active" : ""}`}
          onClick={() => setTab("ops")}
        >
          Ops
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "quality"}
          className={`tab ${tab === "quality" ? "active" : ""}`}
          onClick={() => setTab("quality")}
        >
          Quality
        </button>
      </div>

      {tab === "ops" && (
        <div className="metric-grid">
          <MetricCard icon={<Workflow />} label="Volume" value={metrics.workflow_volume.toString()} />
          <MetricCard icon={<Gauge />} label="Automation" value={`${metrics.automation_rate}%`} />
          <MetricCard icon={<CheckCircle2 />} label="Eval" value={`${metrics.eval_score}%`} />
          <MetricCard icon={<ShieldCheck />} label="Citations" value={`${metrics.citation_faithfulness}%`} />
          <MetricCard icon={<Clock />} label="p95" value={`${metrics.p95_latency_seconds.toFixed(1)}s`} />
          <MetricCard icon={<Activity />} label="Review %" value={`${metrics.human_review_rate}%`} />
          <MetricCard icon={<AlertTriangle />} label="Failures" value={`${metrics.failure_rate}%`} />
          <MetricCard icon={<Activity />} label="Backlog" value={metrics.queue_backlog.toString()} />
        </div>
      )}

      {tab === "quality" && (
        <div className="panel">
          <div className="panel-heading">
            <h2>7 day trends</h2>
            <span className="muted">Nightly eval</span>
          </div>
          {trendsError ? (
            <p className="muted">Unavailable.</p>
          ) : trends ? (
            <div className="trend-grid">
              {TREND_METRICS.map((metric) => (
                <SparklineCard
                  key={metric.key}
                  label={metric.label}
                  color={metric.color}
                  tone={metric.tone}
                  points={trends.series[metric.key] ?? []}
                />
              ))}
            </div>
          ) : (
            <p className="muted">Loading</p>
          )}
        </div>
      )}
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
  tone,
  points,
}: {
  label: string;
  color: string;
  tone: "mint" | "amber" | "rose";
  points: EvalTrendPoint[];
}) {
  const latest = points.length ? points[points.length - 1].score : null;
  const prior = points.length > 1 ? points[points.length - 2].score : null;
  const delta = latest !== null && prior !== null ? latest - prior : null;
  const safePoints = points.length ? points : [{ date: "", score: 0 }];
  const deltaDir = delta === null ? null : delta > 0.005 ? "up" : delta < -0.005 ? "down" : "flat";
  return (
    <div className="trend-card">
      <div className="trend-header">
        <span>{label}</span>
        <strong>{latest === null ? "n/a" : latest.toFixed(2)}</strong>
      </div>
      <Sparkline points={safePoints} color={color} />
      <div className={`trend-delta ${deltaDir ?? ""}`} aria-hidden>
        {delta === null ? " " : deltaDir === "flat" ? "flat" : `${delta > 0 ? "+" : ""}${delta.toFixed(2)}`}
      </div>
      <div className={`meter ${tone}`} style={{ marginTop: 8 }}>
        <div className="meter-bar">
          <div
            className="meter-fill"
            style={{ ["--fill" as never]: `${Math.round((latest ?? 0) * 100)}%` }}
          />
        </div>
      </div>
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
