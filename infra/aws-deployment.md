# AWS Deployment Notes

## Target Services

- ECS Fargate for API, worker, and web services.
- RDS PostgreSQL for durable workflow state.
- ElastiCache Redis for queues, rate limits, and short-lived run status.
- S3 for document uploads, extracted artifacts, and eval reports.
- Secrets Manager for OpenAI and enterprise API credentials.
- CloudWatch or OpenTelemetry collector for logs, traces, and metrics.

## Deployment Shape

```mermaid
flowchart TD
  alb[Application Load Balancer] --> web[Web Service]
  alb --> api[API Service]
  api --> rds[(RDS PostgreSQL)]
  api --> redis[(ElastiCache Redis)]
  api --> s3[(S3 Documents)]
  worker[Worker Service] --> rds
  worker --> redis
  worker --> s3
  api --> secrets[Secrets Manager]
  worker --> secrets
```

## Production Checklist

- Add real SSO integration using OIDC or SAML.
- Replace the in-memory store with SQLAlchemy repositories and migrations.
- Move workflow execution to a queue-backed worker.
- Persist every agent step and tool call.
- Add organization-scoped document indexes.
- Add rate limits and model budget controls per customer.
- Export traces and dashboard metrics to the customer observability stack.
