# Demo script and viva preparation

## Before the session (30 min, once)
1. `make up ENV=dev IMAGE_TAG=<existing ECR tag> ALERT_EMAIL=<email>`, then **confirm the SNS email again**.
2. `make smoke ENV=dev` to prove the stack, then leave it idle (workers at 0 is part of the demo).
3. Open tabs: CloudWatch dashboard `pixelpipe-dev`, ECS service events, GitHub Actions, README on GitHub.
4. Have these ready as backups: `docs/evidence/scaling-report.png`, the alarm email screenshot, the rollback
   events (`docs/evidence/04-rollback.md`), and the destroy/re-apply numbers (`03-iac-destroy-apply.md`).
5. After the demo: `make down ENV=dev` and screenshot Tag Editor (`Project=pixelpipe`).

## 10-minute run of show
| Min | What you do | Rubric row | What to say |
|---|---|---|---|
| 0-1 | Show `docs/architecture.png`, walk arrows 1 to 6 | 1 | Name the Well-Architected pillar each choice serves (`docs/well-architected.md`). Uploads never wait for processing. |
| 1-2 | Terraform module tree, `dev` vs `prod` tfvars | 3 | One set of modules, two environments. Destroyed and rebuilt 70 resources in 2m29s and 1m44s, zero console clicks. |
| 2-5 | `make load ENV=dev COUNT=1000`; dashboard | 2, 6 | Queue climbs, workers go 0 to 10, queue drains, workers return to 0. Open a thumbnail and the DynamoDB item. Expect 1-3 min reaction: SQS metrics are 1-minute. |
| 5-6 | `make chaos ENV=dev` while draining | 6 | Two workers killed; ECS replaces them; image count still matches (we proved 1812 items, 5430 thumbnails). |
| 6-7 | `make poison ENV=dev` | 6 | Corrupt image fails 3 times (3 minutes apart), lands in the DLQ, alarm emails you. Show the email from the earlier run, since the full cycle takes about 10 minutes. |
| 7-9 | GitHub: merged PR with green checks, then `docs/evidence/04-rollback.md` / ECS events | 4 | A broken image is rolled back automatically in about 3.5 minutes. The smoke test is the gate when workers are at zero. |
| 9-10 | IAM role JSON, KMS key, Checkov-blocked PR idea, cost doc | 5, 7 | No keys anywhere (OIDC), exact ARNs, CMK, TLS-only, scans. Cost: scale to zero, Spot, tags, budget, destroy. |

Close with: "Everything you saw is reproducible from one repo, and destroyed with one command."

## Likely questions and good answers
| Question | Answer |
|---|---|
| Why SQS between S3 and the worker? | Buffers bursts, decouples producer and consumer, gives retries and a DLQ, and the queue depth is the metric we scale on. |
| Standard or FIFO? | Standard: order is irrelevant and throughput is nearly unlimited. Duplicates are handled by idempotent writes. |
| How do you avoid duplicate work? | At-least-once delivery is accepted. A DynamoDB conditional write keyed on `bucket/key#etag` makes repeats harmless; a conditional-check failure counts as success. |
| How did you pick the visibility timeout? | Longer than the worst-case processing time (180 s vs a few seconds per image). Too short and a message reappears while still being processed. |
| Why scale on queue depth, not CPU? | CPU lags the real backlog and is near zero while tasks are still starting; queue depth is the demand. Backlog-per-task is the refinement. |
| Scaling limits and delay? | 1-minute SQS metrics plus alarm evaluation plus Fargate start: about 1-3 minutes. `max_tasks` caps cost. Scale-in needs visible + in-flight = 0 for 5 minutes, otherwise busy workers would be killed. |
| Why Fargate Spot? Is it safe? | Up to about 70% cheaper. An interruption sends SIGTERM (2 minutes notice): the worker finishes its image, hands back the rest of the batch, and unfinished messages reappear. One on-demand base task remains. |
| Why not blue/green? | CodeDeploy blue/green for ECS needs a load balancer and target groups; a queue worker has neither. Rolling (100%/200%) with the circuit breaker is the right fit. |
| NAT gateway or VPC endpoints? | Endpoints: no internet path, free gateway endpoints for S3 and DynamoDB. Honest cost: 5 interface endpoints x 2 AZs is about $95/month vs about $43 for a NAT, so we run environments only while in use (ADR 0004, `docs/cost-estimate.md`). |
| Lambda instead of Fargate? | Lambda is simpler for small images. The brief asks for a containerised worker scaled on queue depth, and Fargate handles heavier images and long runs with custom libraries. |
| How do you avoid an infinite loop? | Thumbnails go to a separate bucket; the event filter only matches image suffixes in the uploads bucket. |
| Task role vs execution role? | Execution role: the ECS agent pulls the image, writes logs, reads config. Task role: what the code may do (queue, one bucket read, one bucket write, one table, the key). Both use exact ARNs. |
| How are secrets handled? | SSM Parameter Store SecureString injected through the task definition `secrets`; the CI role uses GitHub OIDC, so there are no access keys. |
| What if DynamoDB throttles? | On-demand absorbs most bursts, the SDK retries with backoff, and the message stays on the queue until the write succeeds. |

## Problems you actually hit (shows real understanding; say them honestly)
1. **GitHub OIDC subject changed** to include owner and repo IDs: the trust policy used the old format and the role could not be assumed. Fixed by reading the real token claims.
2. **Read-only container could not write its heartbeat** into a root-owned `/tmp` mount, so ECS killed tasks every 2 minutes ("failed container health checks"). Fixed with a `/scratch` volume owned by the non-root user.
3. **Pillow CVE** found by Trivy (CRITICAL, fix available): upgraded and rebuilt; the scan gate worked.
4. **Scale-to-zero hides bad deploys** (a stable service with no tasks proves nothing): added the post-deploy smoke test and rollback step.
5. **Least privilege cost a test**: the smoke test needed `HeadObject`; instead of widening the role it now takes the ETag from the PUT response.
6. **Deploy script cloned the service's revision, not the latest**: Terraform changes were lost; now it clones the latest revision (and a hand-registered broken revision must be deregistered).

## Individual contribution
`CONTRIBUTIONS.md` and the Git history (PRs #1 to #9, conventional commits) show who did what. If you worked alone,
say so; if with others, list modules per person there.
