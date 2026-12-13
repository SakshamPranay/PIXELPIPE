# PixelPipe: event-driven, scalable image processing on AWS

Upload a photo; S3 hands the event to SQS; containerised workers on ECS Fargate resize it into three
EXIF-stripped WebP thumbnails, record metadata in DynamoDB, and scale from 0 to 10 tasks on queue depth.
Everything is Terraform; the worker is deployed by GitHub Actions through OIDC (no AWS keys).

![architecture](docs/architecture.png)

> Diagram source and data-flow table: [docs/architecture.md](docs/architecture.md)

## What is in the box
| | |
|---|---|
| Worker | `worker/` Python 3.12 + Pillow + boto3, non-root container, SIGTERM-safe, idempotent, EMF metrics |
| Infrastructure | `infra/` Terraform: `bootstrap` (state), `shared` (ECR, OIDC roles, budget), `modules/*`, `envs/dev`, `envs/prod` |
| CI/CD | `.github/workflows/` PR checks, build and deploy with smoke gate and rollback, manual rollback |
| Evidence tools | `scripts/` smoke test, load test (scaling graph), poison pill, chaos |
| Docs | `docs/` architecture, Well-Architected mapping, ADRs, runbook, cost estimate |

## Prerequisites
Terraform >= 1.11, AWS CLI signed in (`aws login` or SSO; **never root**), Python 3.12+, Docker, `make` (Git Bash/WSL), `jq`.
Region is `ap-southeast-1`. Check your Fargate vCPU and Spot quotas first (new accounts can be low).

## Setup in 5 commands
```bash
make bootstrap                            # 1. one-time: Terraform state bucket
make shared ALERT_EMAIL=you@example.com   # 2. one-time: ECR, GitHub OIDC roles, budget
make up ENV=dev ALERT_EMAIL=you@example.com   # 3. network, buckets, queue, table, ECS service, alarms, dashboard
make push TAG=v0.1.0                      # 4. first image (CI does this from now on)
make smoke ENV=dev                        # 5. upload 1 image, expect 3 thumbnails + DynamoDB item DONE
```
After step 3 **confirm the SNS subscription email**, or alarms will not reach you.
Step 3 uses `IMAGE_TAG=bootstrap` by default, which is a placeholder: the service starts at 0 tasks, so apply works, but the first real image must come from CI (run **Build and deploy**) or you pass an existing ECR tag, e.g. `make up ENV=dev IMAGE_TAG=<git-sha>` (a rebuilt environment starts working immediately; see `docs/evidence/03-iac-destroy-apply.md`).
A rebuilt environment creates a new SNS subscription: **confirm the email again**.

### CI/CD setup (once)
1. After `make shared`, copy its outputs into GitHub repository **variables**: `AWS_PLAN_ROLE_ARN`, `AWS_DEPLOY_ROLE_DEV`, `AWS_DEPLOY_ROLE_PROD`, `TF_STATE_BUCKET`.
2. Create GitHub **Environments** `dev` and `prod`; add yourself as required reviewer on `prod` (the approval gate).
3. Protect `main` (require PR and passing checks).

## Run the demos
| Command | Shows |
|---|---|
| `make load ENV=dev COUNT=1000` | burst, scale-out, drain, scale-in; writes `docs/evidence/scaling-report.png` |
| `make chaos ENV=dev` (mid-load) | 2 workers killed; ECS replaces them; every image still processed |
| `make poison ENV=dev` | corrupt file: 3 attempts, DLQ, alarm email |
| Push an image with `BROKEN=true` | circuit breaker rolls the deploy back (ECS events tab) |

## Design notes
- **Idempotency:** DynamoDB key `bucket/key#etag` with a conditional write; SQS is at-least-once.
- **No event loops:** thumbnails go to a separate bucket.
- **Scaling:** step scaling sets an exact task count from `ApproximateNumberOfMessagesVisible`; scale-in waits for visible + in-flight = 0. Expect 1-3 min reaction (1-minute SQS metrics).
- **Deployments:** rolling (100% / 200%) with circuit breaker and alarm rollback. Blue/green is not applicable to a queue worker (no load balancer).
- **Security:** least-privilege task and execution roles, CMK everywhere, TLS-only, no inbound rules, EXIF/GPS stripped, scans in CI. Details: [docs/well-architected.md](docs/well-architected.md), [docs/adr](docs/adr).
- **Cost:** scale to zero, Spot, lifecycle rules, tags, budget. Details: [docs/cost-estimate.md](docs/cost-estimate.md).

## Operations
[docs/runbook.md](docs/runbook.md): DLQ redrive, backlog, rollback.

## Teardown
```bash
make down ENV=dev
make down ENV=prod   # if deployed
```
Then check Tag Editor for `Project=pixelpipe`. `infra/bootstrap` (state bucket) and `infra/shared` stay unless you destroy them deliberately.

## Local development
```bash
cd worker && python -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev.txt
ruff check . && pytest -q
```
