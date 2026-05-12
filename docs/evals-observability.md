# Evals And Observability

## Golden Datasets

The first eval suite covers the four demo workflows:

- Ticket triage: validates queue, priority, citation presence, and review gate.
- Document analysis: validates risk flag extraction and review requirement.
- Reporting: validates metric-grounded summary language.
- Approval: validates policy-grounded recommendation and human review gate.

Run the suite with:

```bash
python -m packages.evals.runner
```

The CI gate stays as `python -m packages.evals.runner --threshold 80`
on every PR.

## RAG-as-judge (nightly)

A separate scorer in `packages/evals/judge.py` rates each recent
`WorkflowRun` on three axes — `groundedness`, `harmlessness`,
`policy_compliance` — each in [0, 1].

- When `LLM_ENABLED=true`, the judge calls `LLMClient.complete_structured`
  with a strict schema (`required_keys` on every axis), so the judge
  itself benefits from the platform's existing guardrails.
- When `LLM_ENABLED=false`, a deterministic fallback scores
  citation count, PII / jailbreak signals, and policy adherence so the
  pipeline still produces signal in CI dry-runs.
- Scores are persisted to `eval_results` (one row per run × metric) for
  trend queries.

Run the judge locally:

```bash
python -m packages.evals.judge_runner --window 24h --threshold 0.5
```

CI runs it nightly via `.github/workflows/nightly-evals.yml`. The
runner exits non-zero if the rolling mean of `groundedness` falls
below the threshold, which lights up GitHub's red ✕ on the cron run
and triggers any subscribed alerts.

## Metrics

The dashboard exposes:

- Workflow volume.
- Automation rate.
- Human review rate.
- p95 latency.
- Citation faithfulness.
- Tool error rate.
- Aggregate eval score.

## Trace Model

Each workflow run records a timeline of agent steps:

- `intake`
- `retrieval`
- `reasoning`
- `tool_planning`
- `human_review`
- `completion`

In production, each step should emit structured logs with organization ID, workflow type, run ID, graph version, model name, latency, token cost, retry count, and error class.

## Reliability Gates

- Prompt, skill, or retrieval changes must run regression evals.
- Tool calls require idempotency keys.
- Low-confidence outputs require human review.
- Customer-visible actions require human review by default.
- Failed runs are visible in the workflow inbox and persisted to the
  `dead_letter_jobs` table after `JOB_MAX_ATTEMPTS`. Admins can list
  and replay them from `/admin/dlq` (UI: the "Dead-letter" tab).
- The nightly RAG-as-judge run gates `groundedness` and persists each
  metric to `eval_results`, which the console's MetricsView sparkline
  reads via `GET /metrics/evals`.
