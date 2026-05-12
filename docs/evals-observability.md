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
- Failed runs should be visible in the workflow inbox and routed to a dead-letter queue.
