# Enterprise AI Workflow Automation Platform

A production-shaped enterprise AI workflow automation platform. It embeds
LangGraph-style agents inside customer workflows: agents retrieve grounded
company knowledge through RAG, plan and execute audited tool calls, route
risky actions through human review, and emit telemetry and evaluation metrics
for ongoing reliability.

## What's Inside

- **FastAPI service** with auth, multi-tenant routing, idempotent submission,
  knowledge admin, connector configuration, human review, dead-letter
  replay, RAG-as-judge trends, and Prometheus metrics.
- **TypeScript / React console** with workflow creation, inbox, run detail,
  human approvals, knowledge ingestion, connector administration, a
  reliability dashboard with quality sparklines, a dead-letter replay
  tab, and Phase-E error UX (toasts, rate-limit / budget banners, dev
  token warning, root error boundary).
- **LangGraph-style agent runtime** with reusable skills, OpenAI integration,
  and deterministic fallbacks for offline development.
- **RAG** with tenant-scoped embeddings, ACL-aware retrieval, freshness
  signals, ingestion APIs, and optional SSE-KMS S3 storage for raw bytes.
- **Connector framework** with dry-run, retry, audit, and idempotency
  semantics for ticketing, messaging, CRM, documents, webhooks, and approval
  logs.
- **Per-tenant SSO / OIDC** with JIT user provisioning, role mapping,
  encrypted client secrets, revocable session cookies, and an admin API
  to configure providers per organization.
- **Dead-letter queue + replay**: exhausted jobs are persisted to
  `dead_letter_jobs`, surfaced at `GET /admin/dlq`, and can be replayed
  through an admin-only endpoint and console tab. Replay is idempotent
  and audited.
- **RAG-as-judge nightly evaluation**: a deterministic + LLM scorer rates
  every recent workflow on groundedness, harmlessness, and policy
  compliance. A GitHub Actions cron uploads the markdown summary and the
  console renders a "Quality (last 7 days)" sparkline from `eval_results`.
- **Defense-in-depth security**: strict CORS, security headers, body-size
  caps, Redis-backed rate limiting, constant-time auth, audited auth
  failures, LLM input sanitization + PII redaction + jailbreak detection +
  output schema enforcement, per-tenant token + USD budgets, model/base-URL
  allowlist, SSRF-blocking outbound URL policy, Fernet secrets vault,
  mandatory human-approval gate, idempotency replay, connector circuit
  breaker, supply-chain scanning (pip-audit, Bandit, Trivy, npm audit,
  SBOM), hardened containers, runtime anomaly detectors, secure-by-default
  router factory, strict LLM contract, normalized
  `application/problem+json`-style error envelopes, and KMS-encrypted S3
  + RDS.
- **Durable persistence** via SQLAlchemy + Alembic against PostgreSQL,
  with `pytest-alembic` migration drift tests gating every PR.
- **Redis-backed queue** for async workflow execution with retry and
  dead-letter handling.
- **Observability**: structured JSON logging, request/job correlation IDs,
  OpenTelemetry tracing, Prometheus exposition (including
  `worker_dead_letter_total`), dashboard guidance, and per-tenant
  `/metrics/budget` + `/metrics/evals` endpoints.
- **Eval harness** with golden datasets, prompt-injection regression suite,
  CI-friendly threshold gates, and the nightly RAG-as-judge runner.
- **Production Docker images** (non-root, multi-stage, healthchecks) and a
  Terraform stub for AWS ECS / RDS / ElastiCache / S3 / Secrets Manager /
  WAF / VPC endpoints with **customer-managed KMS keys** for RDS at rest
  and S3 SSE-KMS, public-access-block, versioning, and lifecycle
  archival.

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
apps/api/app/security/     Edge middleware, secrets vault, anomaly detectors,
                           secure-by-default APIRouter factory
apps/api/app/sso/          Per-tenant OIDC discovery + callback + admin + JIT
apps/api/app/admin/dlq.py  Dead-letter queue listing + admin replay
packages/agents/guardrails.py   Input sanitize, PII redact, jailbreak detect
packages/agents/budgets.py      Per-tenant token + USD budgets
packages/connectors/security.py SSRF/URL policy, idempotency, circuit breaker
packages/evals/prompt_injection.py  CI-gated prompt-injection eval suite
packages/evals/judge.py    RAG-as-judge scorer (LLM + deterministic fallback)
packages/evals/judge_runner.py  Nightly judge CLI persisting eval_results rows
packages/rag/storage.py    S3DocumentStore with forced SSE-KMS uploads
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

Three credential paths are supported, evaluated in order:

1. **OIDC session cookie** (`wf_session`, configurable via
   `OIDC_SESSION_COOKIE_NAME`). Created by
   `GET /auth/oidc/{org}/callback` after a successful per-tenant OIDC
   exchange and resolved back to a `Principal` via the
   `oidc_sessions` table. Logout is `POST /auth/logout`.
2. **API key** (`Authorization: Bearer wp_<hash>`). Issue with
   `apps.api.app.auth.issue_api_key`, hash-stored in `api_keys`, rotate
   by setting `revoked=True`.
3. **Dev bearer**: `AUTH_DEV_TOKEN` (default `demo-token`) is accepted
   only in `local`/`dev`/`test`. Production refuses to boot if a known
   default is still configured.

Per-tenant OIDC providers are configured via
`PUT /admin/sso/oidc` (admin role). The client secret is encrypted with
`SECRETS_MASTER_KEY` (Fernet), JWTs are verified against the issuer's
JWKS (RS256 / ES256), and role mapping uses the configured `role_claim` +
`role_mapping` JSON with deny-by-default fallback. See `docs/security.md`
for the role-mapping schema and threat model.

Token comparison uses `hmac.compare_digest` and every failed auth attempt
writes an `audit.failed` event with a hashed token fingerprint. Role
hierarchy: `viewer < member < reviewer < admin`.

## Security

Defense-in-depth controls are documented in `docs/security.md`. Highlights:

- **API edge**: strict CORS allowlist, security headers (HSTS, CSP,
  X-Content-Type-Options, X-Frame-Options, Referrer-Policy,
  Permissions-Policy, COOP), 1 MiB body cap (8 MiB on knowledge upload),
  Redis-backed per-tenant rate limiting with in-memory fallback, optional
  `Idempotency-Key` enforcement, `TrustedHostMiddleware` allowlist, and a
  **secure-by-default `APIRouter` factory** (`make_secure_router`) so any
  new route inherits authentication unless it explicitly opts out.
  Errors are returned as `{detail: {code, message, ...}}` so the React
  console can render targeted banners (rate-limit, budget-exceeded,
  dev-token-in-prod, payload-too-large) instead of generic toasts.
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
  rate limit, VPC endpoints for Secrets Manager, S3, and CloudWatch, and
  **customer-managed KMS keys**: one CMK for data (RDS at rest + S3
  SSE-KMS) and a separate CMK for Secrets Manager. The S3 documents
  bucket is configured with public-access-block, versioning, and a
  lifecycle rule that archives noncurrent versions to Glacier after 30
  days.
- **Anomaly**: failed-auth burst detector, LLM cost-spike detector,
  connector circuit breaker, and `worker_dead_letter_total` counter emit
  warning logs and Prometheus counters.
- **Operational safety**: the dead-letter queue persists exhausted jobs
  with their last error so an admin can investigate, replay through
  `POST /admin/dlq/{id}/replay` (idempotent, audit-logged), and observe
  the resulting workflow run from the same console session.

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
`CONNECTOR_URL_ALLOWLIST`, `AUTH_FAILURE_BURST_THRESHOLD`, etc.), the
per-tenant OIDC settings (`OIDC_ENABLED`, `OIDC_SESSION_COOKIE_NAME`,
`OIDC_SESSION_LIFETIME_SECONDS`, `OIDC_CALLBACK_BASE_URL`,
`OIDC_POST_LOGIN_REDIRECT`), the S3 document store
(`S3_DOCUMENTS_BUCKET`, `S3_KMS_KEY_ID`, `S3_REGION`,
`S3_ENDPOINT_URL`), and the frontend build flags (`VITE_APP_ENV`,
`VITE_API_BASE_URL`). Generate a Fernet master key with:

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
- The Compose stack runs migrations before serving the API. `VITE_*`
  build args are wired through `infra/docker-compose.yml` so the web
  image is environment-aware (drives the DevTokenWarning banner).
- Terraform stub in `infra/terraform/` provisions ECS, RDS Postgres,
  ElastiCache Redis, S3 with SSE-KMS + public-access-block + versioning
  + glacier lifecycle, four Secrets Manager secrets (OpenAI key,
  database password, Fernet master key, connector secrets) encrypted
  with a dedicated secrets CMK, a separate **data CMK** applied to RDS
  and the documents bucket, a regional WAFv2 ACL with five AWS managed
  rule sets + a rate-based rule, VPC endpoints for Secrets Manager / S3
  / CloudWatch Logs, and CloudWatch log groups.
- CI runs lint, migrations, **migration drift tests** (`pytest-alembic`),
  the full test suite, the eval gate, the prompt-injection eval gate,
  frontend type-check + build, `pip-audit`, Bandit, `npm audit`, Trivy
  filesystem + image scans, SBOM generation, and Docker image builds on
  every pull request. A **nightly GitHub Actions cron**
  (`.github/workflows/nightly-evals.yml`) runs the RAG-as-judge CLI
  against the staging DB and uploads the markdown summary as an artifact.

## Documentation

- `docs/visuals.md` — Mermaid diagrams: **workflow lifecycle** (queue,
  worker, human gate, DLQ) and **how the code is wired** (web → API →
  services → packages → data).
- `docs/architecture.md` — system architecture and component map (if you
  prefer the diagram in this README).
- `docs/observability.md` — logs, traces, metrics, dashboards, and the
  nightly RAG-as-judge alerting recommendations.
- `docs/security.md` — defense-in-depth model, OIDC SSO, KMS encryption,
  DLQ replay, key rotation, incident response.
- `docs/evals-observability.md` — eval datasets, metric definitions, and
  the RAG-as-judge scoring model.
- `docs/fde-case-study.md` — narrative case study.
