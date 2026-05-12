terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.region
}

variable "environment" {
  type    = string
  default = "staging"
}

variable "region" {
  type    = string
  default = "us-east-1"
}

variable "database_password" {
  type      = string
  sensitive = true
  default   = "change-me"
}

locals {
  name = "workflow-${var.environment}"
  tags = {
    Project     = "enterprise-ai-workflow-platform"
    Environment = var.environment
    ManagedBy   = "terraform"
  }
}

# Networking placeholder. Replace with your VPC module of choice.
resource "aws_vpc" "this" {
  cidr_block           = "10.40.0.0/16"
  enable_dns_hostnames = true
  enable_dns_support   = true
  tags                 = local.tags
}

resource "aws_ecs_cluster" "this" {
  name = "${local.name}-cluster"
  tags = local.tags
}

resource "aws_db_subnet_group" "this" {
  name       = "${local.name}-rds"
  subnet_ids = []
  tags       = local.tags
}

resource "aws_db_instance" "postgres" {
  identifier              = "${local.name}-postgres"
  engine                  = "postgres"
  engine_version          = "16"
  instance_class          = "db.t3.medium"
  allocated_storage       = 20
  storage_encrypted       = true
  db_name                 = "workflow"
  username                = "workflow"
  password                = var.database_password
  skip_final_snapshot     = true
  deletion_protection     = false
  backup_retention_period = 7
  tags                    = local.tags
}

resource "aws_elasticache_replication_group" "redis" {
  replication_group_id       = "${local.name}-redis"
  description                = "Workflow platform Redis"
  engine                     = "redis"
  engine_version             = "7.1"
  node_type                  = "cache.t3.small"
  num_cache_clusters         = 1
  automatic_failover_enabled = false
  apply_immediately          = true
  tags                       = local.tags
}

resource "aws_s3_bucket" "documents" {
  bucket = "${local.name}-documents"
  tags   = local.tags
}

resource "aws_secretsmanager_secret" "openai" {
  name                    = "${local.name}/openai"
  description             = "OpenAI / Groq API key for the workflow platform"
  recovery_window_in_days = 30
  tags                    = local.tags
}

resource "aws_secretsmanager_secret" "database" {
  name                    = "${local.name}/database"
  description             = "Database password for the workflow platform"
  recovery_window_in_days = 30
  tags                    = local.tags
}

resource "aws_secretsmanager_secret_version" "database" {
  secret_id     = aws_secretsmanager_secret.database.id
  secret_string = var.database_password
}

resource "aws_secretsmanager_secret" "vault_master_key" {
  name                    = "${local.name}/secrets-master-key"
  description             = "Fernet master key used to encrypt connector secrets at rest"
  recovery_window_in_days = 30
  tags                    = local.tags
}

resource "aws_secretsmanager_secret" "connector_secrets" {
  name                    = "${local.name}/connector-secrets"
  description             = "Per-connector credentials (webhook, ticketing, CRM, ...)"
  recovery_window_in_days = 30
  tags                    = local.tags
}

# WAF with managed rule sets in front of the ALB.
resource "aws_wafv2_web_acl" "edge" {
  name        = "${local.name}-waf"
  description = "Edge WAF for the workflow platform"
  scope       = "REGIONAL"

  default_action {
    allow {}
  }

  rule {
    name     = "AWSManagedCommon"
    priority = 1
    override_action {
      none {}
    }
    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesCommonRuleSet"
        vendor_name = "AWS"
      }
    }
    visibility_config {
      sampled_requests_enabled   = true
      cloudwatch_metrics_enabled = true
      metric_name                = "${local.name}-common"
    }
  }

  rule {
    name     = "AWSManagedKnownBadInputs"
    priority = 2
    override_action {
      none {}
    }
    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesKnownBadInputsRuleSet"
        vendor_name = "AWS"
      }
    }
    visibility_config {
      sampled_requests_enabled   = true
      cloudwatch_metrics_enabled = true
      metric_name                = "${local.name}-known-bad"
    }
  }

  rule {
    name     = "AWSManagedSqli"
    priority = 3
    override_action {
      none {}
    }
    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesSQLiRuleSet"
        vendor_name = "AWS"
      }
    }
    visibility_config {
      sampled_requests_enabled   = true
      cloudwatch_metrics_enabled = true
      metric_name                = "${local.name}-sqli"
    }
  }

  rule {
    name     = "AWSManagedLinux"
    priority = 4
    override_action {
      none {}
    }
    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesLinuxRuleSet"
        vendor_name = "AWS"
      }
    }
    visibility_config {
      sampled_requests_enabled   = true
      cloudwatch_metrics_enabled = true
      metric_name                = "${local.name}-linux"
    }
  }

  rule {
    name     = "AWSManagedAnonymousIPList"
    priority = 5
    override_action {
      none {}
    }
    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesAnonymousIpList"
        vendor_name = "AWS"
      }
    }
    visibility_config {
      sampled_requests_enabled   = true
      cloudwatch_metrics_enabled = true
      metric_name                = "${local.name}-anon-ip"
    }
  }

  rule {
    name     = "RateLimit"
    priority = 10
    action {
      block {}
    }
    statement {
      rate_based_statement {
        limit              = 2000
        aggregate_key_type = "IP"
      }
    }
    visibility_config {
      sampled_requests_enabled   = true
      cloudwatch_metrics_enabled = true
      metric_name                = "${local.name}-rate"
    }
  }

  visibility_config {
    sampled_requests_enabled   = true
    cloudwatch_metrics_enabled = true
    metric_name                = "${local.name}-waf"
  }

  tags = local.tags
}

# VPC endpoints so secrets, S3, and CloudWatch traffic never leaves the VPC.
resource "aws_vpc_endpoint" "secretsmanager" {
  vpc_id              = aws_vpc.this.id
  service_name        = "com.amazonaws.${var.region}.secretsmanager"
  vpc_endpoint_type   = "Interface"
  private_dns_enabled = true
  tags                = local.tags
}

resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.this.id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  tags              = local.tags
}

resource "aws_vpc_endpoint" "logs" {
  vpc_id              = aws_vpc.this.id
  service_name        = "com.amazonaws.${var.region}.logs"
  vpc_endpoint_type   = "Interface"
  private_dns_enabled = true
  tags                = local.tags
}

resource "aws_cloudwatch_log_group" "api" {
  name              = "/ecs/${local.name}/api"
  retention_in_days = 30
  tags              = local.tags
}

resource "aws_cloudwatch_log_group" "worker" {
  name              = "/ecs/${local.name}/worker"
  retention_in_days = 30
  tags              = local.tags
}

output "cluster_arn" {
  value = aws_ecs_cluster.this.arn
}

output "postgres_endpoint" {
  value = aws_db_instance.postgres.endpoint
}

output "redis_endpoint" {
  value = aws_elasticache_replication_group.redis.primary_endpoint_address
}

output "waf_arn" {
  value       = aws_wafv2_web_acl.edge.arn
  description = "ARN of the regional WAF; associate with the ALB listener."
}

output "secrets_arns" {
  value = {
    openai       = aws_secretsmanager_secret.openai.arn
    database     = aws_secretsmanager_secret.database.arn
    vault_master = aws_secretsmanager_secret.vault_master_key.arn
    connectors   = aws_secretsmanager_secret.connector_secrets.arn
  }
  description = "Pass into ECS task definitions as 'secrets' to inject at runtime."
}

# NOTE: The ALB listener (not included in this stub) must:
#   - Enforce TLS 1.2+ via `ssl_policy = "ELBSecurityPolicy-TLS13-1-2-2021-06"`.
#   - Redirect 80 -> 443 with a fixed `redirect` action.
#   - Be associated with this WAF via `aws_wafv2_web_acl_association`.
#   - Pull the listener cert from ACM.
# See docs/security.md for the full Terraform snippet.
