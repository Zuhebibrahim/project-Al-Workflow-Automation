# Enterprise AI Workflow Automation Platform

A production-shaped enterprise AI workflow automation platform. It embeds
LangGraph-style agents inside customer workflows: agents retrieve grounded
company knowledge through RAG, plan and execute audited tool calls, route
risky actions through human review, and emit telemetry and evaluation metrics
for ongoing reliability.

## What's Inside

- **FastAPI service** with auth, multi-tenant routing, idempotent submission,
  knowledge admin, connector configuration, human review, and Prometheus
  metrics.
- **TypeScript / React console** with workflow creation, inbox, run detail,
  human approvals, knowledge ingestion, connector administration, and a
  reliability dashboard.
- **LangGraph-style agent runtime** with reusable skills, OpenAI integration,
  and deterministic fallbacks for offline development.
- **RAG** with tenant-scoped embeddings, ACL-aware retrieval, freshness
  signals, and ingestion APIs.
- **Connector framework** with dry-run, retry, audit, and idempotency
  semantics for ticketing, messaging, CRM, documents, webhooks, and approval
  logs.
- **Defense-in-depth security**: strict CORS, security headers, body-size
  caps, Redis-backed rate limiting, constant-time auth, audited auth
  failures, LLM input sanitization + PII redaction + jailbreak detection +
  output schema enforcement, per-tenant token + USD budgets, model/base-URL
  allowlist, SSRF-blocking outbound URL policy, Fernet secrets vault,
  mandatory human-approval gate, idempotency replay, connector circuit
  breaker, supply-chain scanning (pip-audit, Bandit, Trivy, npm audit,
  SBOM), hardened containers, and runtime anomaly detectors.
- **Durable persistence** via SQLAlchemy + Alembic against PostgreSQL.
- **Redis-backed queue** for async workflow execution with retry and
  dead-letter handling.
- **Observability**: structured JSON logging, request/job correlation IDs,
  OpenTelemetry tracing, Prometheus exposition, dashboard guidance.
- **Eval harness** with golden datasets, prompt-injection regression suite,
  and CI-friendly threshold gates.
- **Production Docker images** (non-root, multi-stage, healthchecks) and a
  Terraform stub for AWS ECS / RDS / ElastiCache / S3 / Secrets Manager /
  WAF / VPC endpoints.

## Project Structure

```text
apps/
  api/             FastAPI application + worker
  web/             React operations console
packages/
  agents/          LangGraph workflow graphs, skills, tools, LLM client
  connectors/      Enterprise connector adapters (ticketing, CRM, etc.)
  rag/             Knowledge ingestion, embeddings, tenant-aware retrieval
  evals/           Golden datasets, runner, and metric computation
alembic/           Database migrations
infra/             Docker Compose + Terraform stub + deployment notes
tests/             pytest suite covering API, repository, agents, RAG,
                   connectors, queue/worker, evals, auth, and security
                   (edge hardening, LLM guardrails, SSRF/approval gate,
                   secrets vault, anomaly detectors)
docs/              Architecture, observability, security, and case-study
                   writeups
```

Security-relevant modules:

```text
apps/api/app/security/     Edge middleware, secrets vault, anomaly detectors
packages/agents/guardrails.py   Input sanitize, PII redact, jailbreak detect
packages/agents/budgets.py      Per-tenant token + USD budgets
packages/connectors/security.py SSRF/URL policy, idempotency, circuit breaker
packages/evals/prompt_injection.py  CI-gated prompt-injection eval suite
```

## Quick Start

```bash
cp .env.example .env
docker compose -f infra/docker-compose.yml up --build
```

API docs: `http://localhost:8000/docs`. Console: `http://localhost:5173`. The
default development bearer token is `demo-token` and the default
organization is `demo-org`. Override in the console header.

## Local Development

Backend:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
uvicorn apps.api.app.main:app --reload
```

Worker:

```bash
python -m apps.api.worker
```

Frontend:

```bash
cd apps/web
npm install
npm run dev
```

Tests and eval gates:

```bash
pytest -q
python -m packages.evals.runner --threshold 80
python -m packages.evals.prompt_injection_cli
```

## Authentication

- Set `Authorization: Bearer <token>` on every API call. In `local`/`dev`/
  `test` environments the `AUTH_DEV_TOKEN` value (default `demo-token`) maps
  to a fake admin in the configured default org. Production refuses to boot
  if `AUTH_DEV_TOKEN` is still set to a known default.
- Issue real API keys via `apps.api.app.auth.issue_api_key`, store the
  returned raw string outside the database, and rotate by setting `revoked=True`.
- Token comparison uses `hmac.compare_digest` and every failed auth attempt
  writes an `audit.failed` event with a hashed token fingerprint.
- Role hierarchy: `viewer < member < reviewer < admin`.

## Security

Defense-in-depth controls are documented in `docs/security.md`. Highlights:

- **API edge**: strict CORS allowlist, security headers (HSTS, CSP,
  X-Content-Type-Options, X-Frame-Options, Referrer-Policy,
  Permissions-Policy, COOP), 1 MiB body cap (8 MiB on knowledge upload),
  Redis-backed per-tenant rate limiting with in-memory fallback, optional
  `Idempotency-Key` enforcement, and `TrustedHostMiddleware` allowlist.
- **LLM**: input sanitization, PII redaction, jailbreak detection, output
  schema validation, model/base-URL allowlist, per-tenant daily token +
  USD budget, temperature/max-tokens clamps, scrubbed error logs.
- **Connectors**: SSRF / private-network blocking (RFC1918, link-local,
  metadata endpoints), Fernet vault for connector secrets at rest,
  mandatory approval gate (`requires_approval=True` forces
  `waiting_for_human`), idempotency replay protection, per-tenant
  circuit breaker.
- **Supply chain**: CI runs `pip-audit`, Bandit, ruff `S` ruleset, `npm
  audit`, Trivy filesystem + image scans, and Syft SBOM generation.
  Dependabot opens weekly updates.
- **Infra**: containers run as non-root with `read_only` rootfs, dropped
  capabilities, `no-new-privileges`, and `tini` as PID 1. Nginx has full
  security headers and a 1 MiB upload cap. Terraform provisions AWS
  Secrets Manager secrets, a WAFv2 ACL with managed rule sets + IP-based
  rate limit, and VPC endpoints for Secrets Manager, S3, and CloudWatch.
- **Anomaly**: failed-auth burst detector, LLM cost-spike detector, and
  connector circuit breaker emit warning logs and Prometheus counters.

Rotation cadences, incident-response steps, and known limitations of each
control are listed in `docs/security.md`.

## LLM providers (OpenAI-compatible)

The SDK is the official `openai` Python package. Any host that implements the
same **chat completions** API works if you set `OPENAI_BASE_URL` and use that
provider’s API key in `OPENAI_API_KEY`.

**Groq (example)**

1. Create an API key at [console.groq.com](https://console.groq.com/).
2. In `.env`:

```bash
LLM_ENABLED=true
OPENAI_BASE_URL=https://api.groq.com/openai/v1
OPENAI_API_KEY=gsk_your_key_here
MODEL_NAME=llama-3.3-70b-versatile
```

3. Pick `MODEL_NAME` from [Groq’s model list](https://console.groq.com/docs/models)
   (IDs change over time).

Groq is optimized for **chat**, not OpenAI-style **embeddings**. If embedding
calls fail, RAG automatically falls back to deterministic hashed vectors unless
you use a separate embeddings provider or OpenAI for embeddings only.

## Configuration

`.env.example` documents the supported variables, including the security
knobs (`MAX_REQUEST_BODY_BYTES`, `RATE_LIMIT_*`, `LLM_ALLOWED_BASE_URLS`,
`LLM_DAILY_TOKEN_BUDGET`, `LLM_DAILY_USD_BUDGET`, `SECRETS_MASTER_KEY`,
`CONNECTOR_URL_ALLOWLIST`, `AUTH_FAILURE_BURST_THRESHOLD`, etc.). Generate
a Fernet master key with:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Production-only behavior is enforced by
`apps.api.app.config.Settings.validate_for_environment`: production refuses
to start with SQLite, a missing OpenAI key when LLM is enabled, auth
disabled, a default `AUTH_DEV_TOKEN`, or a missing `SECRETS_MASTER_KEY`.

## Deployment

- Multi-stage Docker images run as non-root with `tini` as PID 1,
  `read_only` rootfs, dropped Linux capabilities, `no-new-privileges`,
  and healthchecks.
- The Compose stack runs migrations before serving the API.
- Terraform stub in `infra/terraform/` provisions ECS, RDS Postgres,
  ElastiCache Redis, S3, four Secrets Manager secrets (OpenAI key,
  database password, Fernet master key, connector secrets), a regional
  WAFv2 ACL with five AWS managed rule sets + a rate-based rule, VPC
  endpoints for Secrets Manager / S3 / CloudWatch Logs, and CloudWatch
  log groups.
- CI runs lint, migrations, tests, eval gate, prompt-injection eval gate,
  frontend type-check + build, `pip-audit`, Bandit, `npm audit`, Trivy
  filesystem + image scans, SBOM generation, and Docker image builds on
  every pull request.

## Documentation

- `docs/architecture.md` — system architecture and component map (if you
  prefer the diagram in this README).
- `docs/observability.md` — logs, traces, metrics, and dashboards.
- `docs/security.md` — defense-in-depth model, key rotation, incident
  response.
- `docs/evals-observability.md` — eval datasets and metric definitions.
- `docs/fde-case-study.md` — narrative case study.
