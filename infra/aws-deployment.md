# AWS Deployment Notes

## Target Services

- **ECS Fargate** for the API, worker, and web services (non-root,
  read-only rootfs, dropped capabilities, `no-new-privileges`).
- **ALB** terminating TLS 1.2+ with HTTP→HTTPS redirect, fronted by a
  **WAFv2 ACL** with managed rule sets (Common, KnownBadInputs, SQLi,
  Linux, AnonymousIPList) plus a 2000 req/IP/5min rate-based rule.
- **RDS PostgreSQL** with a customer-managed KMS CMK (`${name}/data`)
  for durable workflow state at rest.
- **ElastiCache Redis** for queues, rate limiters, per-tenant LLM
  budgets, and circuit breaker state.
- **S3** for raw document uploads (forced SSE-KMS via the data CMK),
  extracted artifacts, and eval reports. The bucket has public-access
  block, versioning, and a lifecycle rule that archives non-current
  versions to Glacier after 30 days.
- **KMS** with two customer-managed CMKs (rotation enabled): the data
  CMK encrypts RDS and S3; a separate secrets CMK encrypts the four
  Secrets Manager secrets.
- **Secrets Manager** for the OpenAI API key, database password, the
  Fernet master key used by the secrets vault (connector + OIDC client
  secrets), and per-tenant connector credentials.
- **VPC endpoints** for Secrets Manager, S3, and CloudWatch Logs so
  application traffic never traverses the public internet.
- **CloudWatch** (or an OpenTelemetry collector) for logs, traces, and
  metrics, including `worker_dead_letter_total`,
  `llm_budget_exceeded_total`, and `sso_oidc_callback_error_total`.

See `infra/terraform/main.tf` for the Terraform stub that creates the
WAF, Secrets Manager secrets, and VPC endpoints. The ALB / listener /
ECS task definitions are intentionally left out of the stub because they
depend on customer-specific networking choices; see `docs/security.md`
for the recommended listener configuration.

## Deployment Shape

```mermaid
flowchart TD
  internet[Internet] --> waf[WAF v2]
  waf --> alb[ALB TLS 1.2+]
  alb --> web[Web Service]
  alb --> api[API Service]
  api --> rds[(RDS PostgreSQL)]
  api --> redis[(ElastiCache Redis)]
  api --> s3[(S3 Documents)]
  worker[Worker Service] --> rds
  worker --> redis
  worker --> s3
  api --> secrets[Secrets Manager]
  worker --> secrets
  api -.-> vpce[VPC Endpoints]
  worker -.-> vpce
```

## Production Checklist

- Replace `AUTH_DEV_TOKEN` with a strong random value; the platform
  refuses to start in `production` if it's still the default.
- Generate and store `SECRETS_MASTER_KEY` in Secrets Manager (Fernet
  url-safe 32-byte key).
- Configure per-tenant OIDC via `PUT /admin/sso/oidc`; set
  `OIDC_ENABLED=true`, `OIDC_CALLBACK_BASE_URL` to your ALB hostname,
  and `OIDC_POST_LOGIN_REDIRECT` to the console URL. API keys remain
  available as a fallback while the IdP integration is being validated.
- Set `S3_DOCUMENTS_BUCKET` and `S3_KMS_KEY_ID` to the bucket / data
  CMK output by Terraform so RAG ingestion uploads raw bytes with
  SSE-KMS.
- Tune `LLM_DAILY_TOKEN_BUDGET` and `LLM_DAILY_USD_BUDGET` to
  per-tenant contract limits. The console surfaces utilization at 80 %
  and 100 % via the `BudgetExceededBanner`.
- Populate `CONNECTOR_URL_ALLOWLIST` for any tenant-specific outbound
  webhook destinations; everything else is denied.
- Configure CloudWatch alerts on the security counters described in
  `docs/observability.md`, including `worker_dead_letter_total` and the
  nightly `eval_results` groundedness regression.
- Run `pip-audit`, Bandit, `npm audit`, and Trivy in CI (already wired
  in `.github/workflows/ci.yml`) and gate deploys on green. The
  `Migration drift tests` step (pytest-alembic) fails the PR if a model
  changes without a matching migration.
- Schedule the nightly RAG-as-judge workflow
  (`.github/workflows/nightly-evals.yml`) against the staging DB and
  archive the resulting markdown artifact.
- Subscribe to Dependabot PRs (configured in `.github/dependabot.yml`).
- Rotate API keys and OIDC client secrets every 90 days; rotate
  `SECRETS_MASTER_KEY` every 180 days with a re-encryption job over
  `connector_configs.config` **and**
  `oidc_providers.client_secret_encrypted`.
