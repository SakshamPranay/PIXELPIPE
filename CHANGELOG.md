# Changelog

## [1.0.0] - 2026-12-13
### Added
- Architecture diagram (`docs/architecture.png`), real-price cost estimate, demo script and viva prep.
- Evidence from the live environment: scaling graph, chaos test, poison pill and DLQ alarm, ECS circuit-breaker rollback, destroy and re-apply from empty.
- `IMAGE_TAG` for fresh environments; `scripts/scaling_report.py`.
### Fixed
- GitHub OIDC trust uses the immutable-ID subject format; deploys clone the latest task-definition revision.
- Writable `/scratch` volume for the read-only non-root container (health check was failing).
- Pillow upgraded for a CRITICAL CVE; Trivy action version; smoke test no longer needs `HeadObject`.

## [0.1.0]
### Added
- Worker: SQS long-poll consumer, EXIF-stripping 3-size WebP thumbnails, idempotent DynamoDB write, SIGTERM handling, health check, EMF metrics.
- Terraform: bootstrap state bucket, shared stack (ECR, GitHub OIDC roles, budget), modules network/storage/queue/data/compute/observability, dev and prod environments.
- CI/CD: PR checks (ruff, pytest, terraform fmt/validate/tflint, Checkov, Trivy, plan comment), build/deploy pipeline with smoke-test gate and rollback, manual rollback workflow.
- Scripts: smoke test, load test with scaling report, poison pill, chaos.
