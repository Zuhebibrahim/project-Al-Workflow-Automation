# Observability & Alerting

This platform emits three complementary signals:

## Structured logs

- JSON logs via `apps.api.app.observability.logging`.
- Every request gets a `request_id` (also returned in the `X-Request-Id`
  response header) and is enriched with `organization_id` and `actor`.
- Worker spans include `job_id`, `run_id`, `workflow_type`, and `attempt`.
- Forward stdout to CloudWatch / Loki / Datadog. The format is compatible with
  most pipelines without extra parsing.

## Traces

- `apps.api.app.observability.tracing` initializes OpenTelemetry when the
  `opentelemetry-sdk` package is installed (see `pyproject.toml` `otel` extra).
- Spans cover request handling, worker job processing, and individual LangGraph
  nodes via `traced(...)` context managers.
- Configure an OTLP exporter to ship spans to a managed backend (Tempo,
  Datadog APM, Honeycomb, etc.).

## Metrics

- Per-tenant business metrics are computed in
  `packages/evals/metrics.py:compute_metrics` and surfaced at `GET /metrics`.
- Process-level counters and histograms live in
  `apps.api.app.observability.metrics_registry` and are exposed at
  `GET /metrics/prometheus` for scraping.

### Recommended alerts

| Alert | Threshold | Rationale |
| --- | --- | --- |
| Queue backlog | `queue_backlog > 50 for 5m` | Workers are not keeping up; scale horizontally. |
| Failure rate | `failure_rate > 5% for 10m` | Investigate retries / dead-letter queue. |
| Citation grounding drop | `citation_faithfulness < 80%` | RAG regression or stale index. |
| LLM error rate | `rate(llm_call_errors_total[5m]) > 0.1` | Provider issues or quota. |
| p95 latency | `p95_latency_seconds > 30 for 5m` | Workflow slowdowns. |
| Eval gate | CI eval score < 80 | Block deploys on regression. |
| Auth-failure burst | `auth_failure_burst_total > 0` | Brute-force or credential stuffing from a single IP. |
| Rate-limit blocks | `rate(rate_limit_blocked_total[5m]) > 1` | Misbehaving client or DoS attempt. |
| LLM budget exceeded | `llm_budget_exceeded_total > 0` | Tenant hit token/USD cap; investigate before raising. |
| LLM cost spike | `llm_cost_spike_total > 0` | Rolling-window LLM spend crossed the alarm threshold. |
| Output validation failures | `rate(llm_output_invalid_total[10m]) > 0.05` | Prompt-injection regression or upstream provider drift. |
| Prompt-injection regression | CI `prompt_injection_cli` fails | Guardrail regex regressed; block deploy. |

### Dashboards

- "Workflow ops": volume by type, automation rate, review rate, queue backlog.
- "Reliability": p95 latency, failure rate, tool error rate, retries.
- "RAG quality": citation grounding, stale source share, top retrieved sources.
- "Cost": LLM calls per workflow, average prompt + completion tokens, daily
  per-tenant USD spend (`llm_tokens_total`, `llm_call_total`).
- "Security": `auth_failures_total` by reason, `auth_failure_burst_total`,
  `rate_limit_blocked_total` by route group, `llm_budget_exceeded_total`,
  `llm_output_invalid_total`, `llm_cost_spike_total`.
