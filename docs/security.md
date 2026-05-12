# Security model

This document describes the defense-in-depth controls applied across the
Enterprise AI Workflow Automation Platform, the trust boundaries it
assumes, and the rotation / incident-response expectations for operators.

## Trust boundaries

```
Internet  --(WAF + TLS 1.2+)-->  ALB
ALB       --(security headers + rate limit + body cap)-->  FastAPI
FastAPI   --(auth + RBAC + tenant scope)-->  WorkflowService
WorkflowService --(input sanitize + PII redact + jailbreak + budget)--> LLM
WorkflowService --(URL allowlist + secrets vault + approval gate + idempotency)--> Connectors
Connectors      -->  External SaaS systems
```

Every arrow is a security boundary with at least two independent controls.
A failure in any single layer (a missed CORS allowlist, a bad regex in PII
redaction, a misbehaving connector) does not breach the next layer.

## API edge controls

| Control | Code | Notes |
|---|---|---|
| Strict CORS | `apps/api/app/main.py` | Explicit methods + headers; only configured origins. |
| Security headers | `apps/api/app/security/middleware.py` | HSTS, CSP, Referrer-Policy, COOP, COEP. |
| Request size cap | `apps/api/app/security/middleware.py` | 1 MiB default, 8 MiB for knowledge upload. |
| Rate limiting | `apps/api/app/security/middleware.py` | Token bucket per `(org, route_group, IP)` with Redis backing and in-memory fallback. |
| TrustedHost | `apps/api/app/main.py` | Allow-list of hostnames in production. |
| Constant-time auth | `apps/api/app/auth.py` | `hmac.compare_digest` for tokens and org check. |
| Auth-failure audit | `apps/api/app/auth.py` | Every 401 writes an `audit.failed` row with hashed prefix. |
| Idempotency-Key | `apps/api/app/main.py` | Optional in dev, required in prod for `POST /workflows` & `POST /knowledge/documents`. |

## LLM controls

| Control | Code |
|---|---|
| Input sanitization | `packages/agents/guardrails.py` |
| PII redaction | `packages/agents/guardrails.py` |
| Jailbreak detection | `packages/agents/guardrails.py` |
| Output schema validation | `packages/agents/guardrails.py` |
| Model/base-URL allowlist | `packages/agents/llm.py` |
| Per-tenant token + USD budgets | `packages/agents/budgets.py` |
| Temperature + max-tokens clamps | `packages/agents/llm.py` |
| Prompt-injection eval suite | `packages/evals/prompt_injection.py` (CI-gated) |

Limitations:

- PII redaction is regex-based and not a replacement for a DLP product.
- Jailbreak detection is intentionally high-recall; it escalates the run
  to human review rather than blocking outright.
- Budgets are tracked per UTC day; very short spikes can still happen
  within a single LLM call.

## Connector controls

| Control | Code |
|---|---|
| SSRF / private-network block | `packages/connectors/security.py` |
| Outbound URL allowlist (per-tenant) | `packages/connectors/security.py` |
| Secrets encryption at rest | `apps/api/app/security/secrets_vault.py` |
| Mandatory approval gate | `apps/api/app/services/workflow_service.py` |
| Idempotency replay | `packages/connectors/base.py` |
| Circuit breaker | `packages/connectors/security.py` |

The approval gate is the over-protect default: any planned tool call on a
connector marked `requires_approval=True` forces the run into
`waiting_for_human` regardless of confidence. The reviewer must submit an
explicit `decision="approve"` before the platform will execute the tool.

## Supply chain

- `pip-audit`, `Bandit`, and ruff's `S` ruleset run in CI.
- `npm audit` runs against the frontend build.
- Trivy scans the filesystem and both container images on every CI run.
- Syft generates SBOMs (SPDX) for both images and uploads them as
  artifacts.
- Dependabot opens weekly PRs for `pip`, `npm`, `docker`, and
  `github-actions` ecosystems.

## Infrastructure

- Both Docker images run as non-root (uid 1000).
- `docker-compose` runs services with `read_only: true`, dropped
  capabilities, `no-new-privileges`, and a small writable tmpfs.
- Nginx has security headers, body-size caps, `server_tokens off`, and a
  cache-control split between `/assets/*` (long-lived immutable) and the
  app shell (`no-store`).
- Terraform creates AWS Secrets Manager secrets for the OpenAI key, the
  database password, the Fernet master key, and connector secrets, plus
  a regional WAF with managed rule sets and a 2000 req/IP/5min
  rate-limit rule. VPC endpoints for Secrets Manager, S3, and CloudWatch
  Logs ensure runtime traffic stays inside the VPC.

## Key rotation

| Secret | Owner | Cadence |
|---|---|---|
| `AUTH_DEV_TOKEN` | platform | per-deploy |
| API keys (`wp_...`) | tenant admin | 90 days |
| `OPENAI_API_KEY` | platform | 90 days |
| `SECRETS_MASTER_KEY` (Fernet) | platform | 180 days (re-encrypt connector configs) |
| Database password | platform | 180 days |

`SECRETS_MASTER_KEY` rotation must run a re-encryption job over
`connector_configs.config` so existing rows can still be decrypted.

## Incident response

1. **Auth-failure burst alert**: a single IP exceeding
   `AUTH_FAILURE_BURST_THRESHOLD` within
   `AUTH_FAILURE_BURST_WINDOW_SECONDS` emits a warning log and
   increments `auth_failure_burst_total`. Page if it persists more than 5
   minutes.
2. **LLM cost spike**: `llm_budget_exceeded_total` increases when a
   tenant exceeds their daily budget. Investigate before raising the
   limit.
3. **Connector circuit open**: `ConnectorCircuitBreaker` opens after the
   configured failure threshold within the window. Manual intervention
   required to reset the connector configuration.
4. **Suspected secret leak**: rotate the affected secret in AWS Secrets
   Manager, redeploy, audit recent `audit_events` for `auth.failed` and
   downstream tool calls, and rotate `SECRETS_MASTER_KEY` if connector
   credentials are implicated.

## Dependency review cadence

- Dependabot PRs reviewed weekly.
- CI Trivy / pip-audit failures block merges.
- SBOM artifacts uploaded on every CI run; retained for 90 days.

## Local dev relaxations

When `APP_ENV=local`, the platform relaxes several controls so
contributors aren't blocked:

- The deterministic dev Fernet key is derived from `AUTH_DEV_TOKEN`.
- Rate limits fall back to per-process counters when Redis is down.
- `Idempotency-Key` is optional.
- The `auth_dev_token` bearer is accepted.

None of these relaxations apply when `APP_ENV=production`; the
`Settings.validate_for_environment()` startup check refuses to boot if
any of them are still in effect.
