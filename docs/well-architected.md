# Well-Architected mapping

| Pillar | Design choice | Where |
|---|---|---|
| **Operational Excellence** | 100% Terraform (modules, env tfvars, remote state), CI/CD with smoke-test gate, structured JSON logs, dashboard, runbook | `infra/`, `.github/workflows/`, `docs/runbook.md` |
| **Security** | OIDC (no keys), separate task and execution roles with exact ARNs, CMK for S3/SQS/DynamoDB/SNS/Logs, TLS-only policies, private subnets, no inbound SG rules, EXIF/GPS stripping, non-root read-only container, Checkov/Trivy/ECR scans | `modules/compute`, `modules/storage`, `infra/shared` |
| **Reliability** | SQS decouples upload from processing; DLQ for poison messages; visibility timeout retries; idempotent writes; 2 AZs; ECS auto-healing + container health check; circuit-breaker rollback; PITR | `modules/queue`, `modules/compute`, `worker/app` |
| **Performance Efficiency** | Scale on real demand (queue depth) from 0 to 10 tasks; long polling and batches of 10; separate bucket avoids event loops; right-sized 0.5 vCPU / 1 GB | `modules/compute` |
| **Cost Optimization** | Scale to zero, Fargate Spot, on-demand DynamoDB, S3/ECR/log lifecycle, free gateway endpoints, budget alert, destroy after demo | `docs/cost-estimate.md` |
| **Sustainability** | Zero idle compute, Spot uses spare capacity, WebP outputs are smaller, expiring raw uploads | `terraform.tfvars` |
