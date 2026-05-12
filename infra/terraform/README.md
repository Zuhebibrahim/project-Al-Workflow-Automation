# AWS Terraform Stub

This module reproduces the high-level AWS architecture described in
[`../aws-deployment.md`](../aws-deployment.md). It is intentionally minimal so
operators can extend it with their own networking, IAM, and secret management
conventions.

```text
modules/
  network/         VPC, subnets, security groups (TODO)
  data/            RDS Postgres + ElastiCache Redis
  compute/         ECS Fargate cluster, services, task definitions
  edge/            CloudFront + ALB + ACM certs
  observability/   CloudWatch dashboards, alarms
```

## Quickstart (sketch)

```bash
cd infra/terraform
terraform init
terraform apply -var="environment=staging"
```

What the current stub creates:

- ECS cluster, RDS Postgres instance, ElastiCache Redis replication group,
  S3 documents bucket, CloudWatch log groups.
- Two customer-managed KMS CMKs with automatic rotation enabled:
  `${name}/data` (RDS at rest, S3 SSE-KMS) and `${name}/secrets`
  (Secrets Manager). Outputs `kms_keys.data_arn` /
  `kms_keys.secrets_arn`.
- Four AWS Secrets Manager secrets — OpenAI API key, database password,
  Fernet secrets-vault master key, connector secrets — all encrypted
  with the secrets CMK.
- The documents bucket with `aws_s3_bucket_public_access_block` (block
  all), versioning enabled, SSE-KMS forced via
  `aws_s3_bucket_server_side_encryption_configuration`, and a lifecycle
  rule that archives non-current versions to Glacier after 30 days.
  Output `documents_bucket.arn`.
- A regional `aws_wafv2_web_acl` with five AWS managed rule sets
  (CommonRuleSet, KnownBadInputs, SQLi, Linux, AnonymousIPList) plus a
  rate-based rule (2000 requests / 5 minutes / IP).
- VPC endpoints for Secrets Manager, S3, and CloudWatch Logs.

Real production usage should:

1. Pin provider versions and use a remote state backend (S3 + DynamoDB).
2. Wire each `aws_secretsmanager_secret` ARN into the ECS task
   definition `secrets` block (output `secrets_arns`).
3. Associate `aws_wafv2_web_acl.edge` with your ALB via
   `aws_wafv2_web_acl_association` (output `waf_arn`).
4. Configure the ALB HTTPS listener with
   `ssl_policy = "ELBSecurityPolicy-TLS13-1-2-2021-06"` and an HTTP→HTTPS
   redirect.
5. Add GuardDuty, AWS Config, and a private hosted zone in front of the
   ALB.
6. Use separate task definitions for API and worker with autoscaling
   policies driven by queue backlog (CloudWatch + Application Auto
   Scaling).
7. Set `SECRETS_MASTER_KEY` to the value of the Fernet secret created by
   this module and rotate it every 180 days with a re-encryption job
   that re-encrypts `connector_configs.config` **and**
   `oidc_providers.client_secret_encrypted`.
8. Wire the documents bucket into the API task as
   `S3_DOCUMENTS_BUCKET` + `S3_KMS_KEY_ID` so RAG ingestion uploads raw
   bytes with SSE-KMS. Without those env vars set the platform stays
   in-DB only (safe default for local dev).
