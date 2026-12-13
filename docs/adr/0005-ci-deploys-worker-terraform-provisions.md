# ADR 0005: CI deploys the worker; Terraform provisions the infrastructure
**Status:** accepted

**Context:** The brief says "Provision with Terraform and deploy worker via CI". A CI role able to run `terraform apply` needs broad IAM rights.

**Decision:** GitHub Actions authenticates with OIDC to a deploy role that can only push to ECR, register a task definition, update one service and pass two roles. Pull requests use a read-only role for `terraform plan`. `terraform apply` is run by a human with their own credentials. The ECS service ignores `task_definition` and `desired_count` changes so CI and autoscaling do not fight Terraform.

**Consequences:** Least privilege for the pipeline. A compromised workflow cannot create infrastructure. Deployment is rolling with the ECS circuit breaker plus a smoke test gate; blue/green is not applicable because a queue worker has no load balancer or target groups.
