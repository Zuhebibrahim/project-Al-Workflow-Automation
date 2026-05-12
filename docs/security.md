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
| Request size cap | `apps/api/app/security/middleware.py` | 1 MiB default, 8 MiB for knowledge upload; rejects with `{code: payload_too_large}`. |
| Rate limiting | `apps/api/app/security/middleware.py` | Token bucket per `(org, route_group, IP)` with Redis backing and in-memory fallback; 429 carries `{code: rate_limited, retry_after}`. |
| TrustedHost | `apps/api/app/main.py` | Allow-list of hostnames in production. |
| Constant-time auth | `apps/api/app/auth.py` | `hmac.compare_digest` for tokens and org check. |
| Auth-failure audit | `apps/api/app/auth.py` | Every 401 writes an `audit.failed` row with hashed prefix. |
| Idempotency-Key | `apps/api/app/main.py` | Optional in dev, required in prod for `POST /workflows` & `POST /knowledge/documents`. |
| Secure-by-default router | `apps/api/app/security/router.py` | `make_secure_router` attaches auth deps unless the route is explicitly listed in `PUBLIC_PATHS`. Regression test in `tests/test_security_router.py` walks every registered route. |

## Authentication paths

The platform supports three credential paths, resolved in this order on every request:

1. **OIDC session cookie** — set by the per-tenant SSO callback. The
   cookie value is a session id that maps to an `oidc_sessions` row
   bound to `(organization_id, principal_email, role, expires_at)`.
   Constant-time compare, `httponly + secure + samesite=lax`, revocable
   via `POST /auth/logout`.
2. **API key** — `Authorization: Bearer wp_<hash>`, hash-stored in
   `api_keys`. Rotation = set `revoked=True`.
3. **Dev bearer** — `AUTH_DEV_TOKEN`, accepted only in
   `local`/`dev`/`test`. Production refuses to boot if still set to a
   known default.

### Per-tenant OIDC (Phase A)

Configured per organization via `PUT /admin/sso/oidc` (admin role):

```json
{
  "issuer": "https://acme.okta.com",
  "client_id": "...",
  "client_secret": "...",
  "audience": "wf-platform",
  "scopes": ["openid", "email", "profile"],
  "email_claim": "email",
  "role_claim": "groups",
  "role_mapping": {
    "wf-admins": "admin",
    "wf-reviewers": "reviewer",
    "wf-members": "member"
  },
  "jit_provision": true
}
```

Implementation notes:

- The `client_secret` is encrypted with `SECRETS_MASTER_KEY` (Fernet
  vault) before being written to `oidc_providers`. Plaintext never
  hits the database.
- Discovery documents and JWKS are cached for
  `OIDC_DISCOVERY_CACHE_SECONDS` (default 1h).
- ID tokens are verified with RS256 / ES256 only. `aud`, `iss`,
  `exp`, and `nonce` are checked.
- Role mapping is deny-by-default: a claim that doesn't match the
  configured `role_mapping` falls back to `viewer`. Operators can
  explicitly map a missing claim to `member` if desired.
- `jit_provision=true` creates a user row in the configured org on
  first login. `false` requires the email to already exist.
- A replay-protected `state` parameter (10-minute TTL) guards the
  authorization request.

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
  capabilities, `no-new-privileges`, and a small writable tmpfs. The
  web build accepts `VITE_API_BASE_URL` and `VITE_APP_ENV` build args
  so non-local images surface the DevTokenWarning banner when a known
  dev token is still configured.
- Nginx has security headers, body-size caps, `server_tokens off`, and a
  cache-control split between `/assets/*` (long-lived immutable) and the
  app shell (`no-store`).
- Terraform creates AWS Secrets Manager secrets for the OpenAI key, the
  database password, the Fernet master key, and connector secrets,
  encrypted with a **dedicated secrets KMS CMK** (`${name}/secrets`).
  RDS Postgres and the documents S3 bucket are encrypted with a
  separate **data KMS CMK** (`${name}/data`). Rotation is enabled on
  both CMKs.
- The documents bucket has `public_access_block` (block all), versioning
  enabled, SSE-KMS forced via
  `aws_s3_bucket_server_side_encryption_configuration`, and a lifecycle
  rule that archives non-current versions to Glacier after 30 days.
- A regional WAF with managed rule sets and a 2000 req/IP/5min
  rate-limit rule fronts the ALB. VPC endpoints for Secrets Manager,
  S3, and CloudWatch Logs ensure runtime traffic stays inside the VPC.

## Document encryption at rest (Phase B)

When `S3_DOCUMENTS_BUCKET` and `S3_KMS_KEY_ID` are set, the knowledge
ingestion service writes raw bytes to S3 with
`ServerSideEncryption=aws:kms` and `SSEKMSKeyId=<env>`, then persists
the resulting `s3://...` URI to `knowledge_documents.raw_uri`. If the
bucket env var is unset (local dev), ingestion stays in-DB only.

`packages/rag/storage.py` enforces SSE-KMS at the client side and
upload tests use `moto[s3]` to assert the headers are present on every
`put`. The Terraform bucket policy refuses any object without
`x-amz-server-side-encryption: aws:kms` and any TLS-less request.

## Dead-letter queue + replay (Phase C)

Jobs that exhaust `JOB_MAX_ATTEMPTS` are persisted to the
`dead_letter_jobs` table with their last error, attempt count, and the
serialized payload. The worker writes the DLQ row and the corresponding
`audit.failed.dead_letter` event in a **separate, dedicated SQLAlchemy
session** so a failing main transaction can't roll them back.
`worker_dead_letter_total` is incremented on every move.

Admin replay:

- `GET /admin/dlq` lists DLQ entries scoped to the caller's org.
  `?include_replayed=true` includes previously replayed rows.
- `POST /admin/dlq/{id}/replay` (admin role) re-enqueues the underlying
  job, resets the workflow run, marks `replayed_at` + `replayed_by`,
  and writes an audit event. Idempotent: replaying an already-replayed
  row returns 409 `{code: dlq_already_replayed}`.

Tests in `tests/test_dlq.py` cover the worker-failure → DLQ → replay →
success round trip, idempotency, and the admin-only authorization
gate.

## Key rotation

| Secret | Owner | Cadence |
|---|---|---|
| `AUTH_DEV_TOKEN` | platform | per-deploy |
| API keys (`wp_...`) | tenant admin | 90 days |
| OIDC `client_secret` | tenant admin | 90 days, re-PUT to `/admin/sso/oidc` |
| OIDC sessions | platform | TTL = `OIDC_SESSION_LIFETIME_SECONDS` (default 12h); revoke any session via `POST /auth/logout` |
| `OPENAI_API_KEY` | platform | 90 days |
| `SECRETS_MASTER_KEY` (Fernet) | platform | 180 days (re-encrypt connector configs + OIDC client secrets) |
| Database password | platform | 180 days |
| KMS data CMK | platform | yearly (AWS automatic key rotation enabled) |
| KMS secrets CMK | platform | yearly (AWS automatic key rotation enabled) |

`SECRETS_MASTER_KEY` rotation must run a re-encryption job over
`connector_configs.config` **and** `oidc_providers.client_secret_encrypted`
so existing rows can still be decrypted. KMS CMKs are rotated by AWS
once per year; deleting a CMK requires a 7–30 day pending-deletion
window so accidental loss of the data CMK does not immediately brick
the cluster.

## Incident response

1. **Auth-failure burst alert**: a single IP exceeding
   `AUTH_FAILURE_BURST_THRESHOLD` within
   `AUTH_FAILURE_BURST_WINDOW_SECONDS` emits a warning log and
   increments `auth_failure_burst_total`. Page if it persists more than 5
   minutes.
2. **LLM cost spike**: `llm_budget_exceeded_total` increases when a
   tenant exceeds their daily budget. The console renders the
   `BudgetExceededBanner` (yellow at 80 %, red at 100 %) based on
   `GET /metrics/budget`. Investigate before raising the limit.
3. **Connector circuit open**: `ConnectorCircuitBreaker` opens after the
   configured failure threshold within the window. Manual intervention
   required to reset the connector configuration.
4. **Dead-letter spike**: `worker_dead_letter_total` increases when a
   job exhausts retries. Inspect the entry in the console's
   "Dead-letter" tab (`GET /admin/dlq`), confirm the root cause, then
   either fix the upstream issue and replay, or delete the row.
5. **OIDC outage**: if an IdP's discovery doc or JWKS becomes
   unreachable, new sessions fail closed (existing cookie sessions
   continue to work until expiry). Operators can fall back to API keys
   by issuing a tenant admin a `wp_...` key while the IdP recovers.
6. **Suspected secret leak**: rotate the affected secret in AWS Secrets
   Manager, redeploy, audit recent `audit_events` for `auth.failed`,
   `sso.oidc.callback.error`, `dlq.replay`, and downstream tool calls,
   and rotate `SECRETS_MASTER_KEY` if connector credentials or OIDC
   client secrets are implicated.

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
