# AWS Deployment Notes

## Target Services

- **ECS Fargate** for the API, worker, and web services (non-root,
  read-only rootfs, dropped capabilities, `no-new-privileges`).
- **ALB** terminating TLS 1.2+ with HTTP→HTTPS redirect, fronted by a
  **WAFv2 ACL** with managed rule sets (Common, KnownBadInputs, SQLi,
  Linux, AnonymousIPList) plus a 2000 req/IP/5min rate-based rule.
- **RDS PostgreSQL** (encrypted storage) for durable workflow state.
- **ElastiCache Redis** for queues, rate limiters, per-tenant LLM
  budgets, and circuit breaker state.
- **S3** for document uploads, extracted artifacts, and eval reports.
- **Secrets Manager** for the OpenAI API key, database password, the
  Fernet master key used by the connector secrets vault, and per-tenant
  connector credentials.
- **VPC endpoints** for Secrets Manager, S3, and CloudWatch Logs so
  application traffic never traverses the public internet.
- **CloudWatch** (or an OpenTelemetry collector) for logs, traces, and
  metrics.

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
- Add SSO via OIDC or SAML in front of the API token issuance flow.
- Tune `LLM_DAILY_TOKEN_BUDGET` and `LLM_DAILY_USD_BUDGET` to per-tenant
  contract limits.
- Populate `CONNECTOR_URL_ALLOWLIST` for any tenant-specific outbound
  webhook destinations; everything else is denied.
- Configure CloudWatch alerts on the security counters described in
  `docs/observability.md`.
- Run `pip-audit`, Bandit, `npm audit`, and Trivy in CI (already wired
  in `.github/workflows/ci.yml`) and gate deploys on green.
- Subscribe to Dependabot PRs (configured in `.github/dependabot.yml`).
- Rotate API keys every 90 days; rotate `SECRETS_MASTER_KEY` every 180
  days with a re-encryption job over `connector_configs.config`.
