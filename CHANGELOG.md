# Changelog

## [Unreleased]
### Added
- Worker: SQS long-poll consumer, EXIF-stripping 3-size WebP thumbnails, idempotent DynamoDB write, SIGTERM handling, health check, EMF metrics.
- Terraform: bootstrap state bucket, shared stack (ECR, GitHub OIDC roles, budget), modules network/storage/queue/data/compute/observability, dev and prod environments.
- CI/CD: PR checks (ruff, pytest, terraform fmt/validate/tflint, Checkov, Trivy, plan comment), build/deploy pipeline with smoke-test gate and rollback, manual rollback workflow.
- Scripts: smoke test, load test with scaling report, poison pill, chaos.
