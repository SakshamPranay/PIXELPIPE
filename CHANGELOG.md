# Changelog

## [1.3.0] - 2026-12-13
### Added
- Redesigned web UI: hero with lifetime totals (`/api/summary`), live pipeline diagram with animated flow, live chart of queue depth and workers, guided demo, draggable before/after slider, journey timeline, privacy chips, "How it works" with the architecture diagram, dark/light theme.
- 38 headless UI checks; live end-to-end test now covers the lifetime totals.

## [1.2.0] - 2026-12-13
### Added
- Web UI shows original vs thumbnails: resolution, megapixels, file size, savings, true-pixel-size outputs, size bars, removed EXIF (GPS, camera, capture time) and timing; "Process sample photo" button.
- Worker records original details and per-output dimensions/bytes in `meta.json` and DynamoDB; `/api/sample`; `scripts/make_seed_photo.py`.
- `web_e2e.py` proves it from downloaded bytes (23 checks); 25 headless UI checks.

## [1.1.0] - 2026-12-13
### Added
- Web front end (`frontend/`): upload with drag and drop, live queue and worker status, gallery with viewer, scaling-demo burst button. Served by API Gateway + Lambda; access code required; off unless `enable_frontend`.
- `scripts/web_e2e.py` (14 end-to-end checks), 10 API unit tests, 16 headless UI checks; `make web-url`, `make web-test`.
- ADR 0006 (why the page is served by Lambda instead of CloudFront).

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
