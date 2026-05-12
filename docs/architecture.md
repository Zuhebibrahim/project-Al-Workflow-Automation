# Architecture

## System Boundaries

The platform is organized around explicit workflow APIs rather than an open-ended chat surface. FastAPI owns authentication, persistence, workflow records, audit logging, and integration boundaries. Agent packages own workflow reasoning and tool decisions. The React app presents an enterprise operations console for review, observability, and configuration.

```mermaid
flowchart TD
  user[Operations User] --> web[React Operations Console]
  web --> api[FastAPI Workflow API]
  api --> auth[Auth And Tenancy]
  api --> store[(PostgreSQL)]
  api --> cache[(Redis)]
  api --> runtime[Agent Runtime]
  runtime --> rag[RAG Service]
  runtime --> skills[Reusable Skills]
  runtime --> tools[Enterprise Tool Registry]
  rag --> knowledge[Company Knowledge Index]
  tools --> external[Mock Enterprise APIs]
  api --> evals[Evaluation Service]
  api --> metrics[Metrics And Audit Logs]
```

## Repository Layout

- `apps/api`: FastAPI app, API routers, models, service adapters, and persistence-ready schemas.
- `apps/web`: TypeScript React dashboard for workflow inbox, agent timeline, knowledge, skills, analytics, and configuration.
- `packages/agents`: Workflow graphs, reusable skills, state models, and enterprise tool wrappers.
- `packages/rag`: Knowledge ingestion and retrieval utilities.
- `packages/evals`: Golden datasets and regression evaluation runner.
- `infra`: Docker, Compose, and AWS deployment notes.
- `docs`: Customer scenario, architecture, and FDE case study.

## Workflow Model

Every workflow run uses the same lifecycle:

1. Intake: normalize the source item into a typed workflow payload.
2. Retrieval: gather relevant company knowledge and historical examples.
3. Reasoning: classify, extract, summarize, or recommend an action.
4. Tool planning: determine whether an enterprise action is safe and useful.
5. Human review: gate higher-risk actions before execution.
6. Completion: persist results, citations, tool calls, metrics, and audit events.

## Data Model

Core entities:

- Organization, user, role, and customer configuration.
- Workflow item with type, priority, source system, owner, and status.
- Agent run with workflow type, graph version, status, latency, token cost, and result.
- Agent step with node name, inputs, outputs, errors, and timestamps.
- Retrieval citation with source document, chunk ID, score, and excerpt.
- Tool call with tool name, request ID, arguments, status, and response summary.
- Human decision with reviewer, decision, notes, and override reason.
- Evaluation result with dataset, metric, score, and regression status.

## Integration Safety

Enterprise actions are typed, idempotent, and auditable. Destructive or externally visible actions require human approval unless the customer configuration marks the action as low risk. Tool calls include request IDs so retries do not duplicate side effects.

## Security Boundaries

Each layer in the diagram is also a defense-in-depth boundary:

- **Network → API**: WAFv2 ACL + TLS 1.2+ at the ALB; FastAPI middleware adds strict CORS, security headers, body-size caps, and rate limits.
- **API → Agent runtime**: bearer + API-key auth with constant-time compare, RBAC, tenant scoping, idempotency replay, and audited auth failures.
- **Agent → LLM**: input sanitization, PII redaction, jailbreak detection, output schema validation, model/base-URL allowlist, per-tenant token + USD budgets, and temperature/max-tokens clamps.
- **Agent → RAG**: tenant-scoped retrieval with ACL filtering and freshness signals.
- **Agent → Tools**: SSRF-blocking outbound URL policy, Fernet-encrypted connector secrets at rest, mandatory human-approval gate on `requires_approval=True` tools, idempotency replay, and a per-connector circuit breaker.

Full controls, rotation cadences, and incident-response steps are documented in [`security.md`](security.md).

## Runtime Choice

The scaffold keeps the workflow implementation pure Python and LangGraph-shaped so the project can run locally without external services. Production integration can replace the simple graph runner with LangGraph nodes while keeping the same state model, skills, tools, and API contracts.
