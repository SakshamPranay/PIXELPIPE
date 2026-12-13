---
title: "PixelPipe: Event-Driven, Scalable Image Processing on AWS"
subtitle: "Complete project documentation: what happens, how it happens, and why"
---

# 1. Summary

PixelPipe is a cloud microservice that turns every uploaded photo into three web-ready WebP sizes (150, 400 and 800 pixels), removes the private metadata hidden inside the photo (GPS location, camera model, capture time), and records the result. It is built entirely from managed AWS services and is created, changed and deleted by code.

The design goal is simple to state: **uploading must never wait for processing, a burst of uploads must be absorbed without losing a single image, and nothing should run (or cost money) when nobody is uploading.**

| Item | Value |
|---|---|
| Use case | UC15: Event-Driven, Scalable Image Processing Microservice |
| Region | Asia Pacific (Singapore), `ap-southeast-1` |
| Pipeline | S3 upload event, SQS queue (with dead-letter queue), ECS Fargate workers, S3 thumbnails, DynamoDB metadata |
| Scaling | 0 to 10 workers, driven by `ApproximateNumberOfMessagesVisible` |
| Infrastructure | 100% Terraform (modules, dev and prod environments, remote state) |
| Delivery | GitHub Actions, OIDC (no stored keys), image scan, rolling deploy, automatic rollback |
| Front end | Web page served by API Gateway and Lambda (upload, live pipeline, before/after comparison) |
| Source code | https://github.com/SakshamPranay/PIXELPIPE |

**Headline results, measured on the live system:** a 4000 x 3000 phone photo of 2.91 MB (with GPS and camera data inside) became three files of 2.4, 12.9 and 29.5 KB with none of that data; a burst of 1000 images scaled the workers from 0 to 10 in about 3 minutes and drained in about 6; two workers killed mid-burst lost no image; a deliberately broken release rolled back by itself in about 3.5 minutes; and the whole environment (70 resources) was destroyed in 2 min 29 s and rebuilt from empty in 1 min 44 s.

# 2. The problem and the requirements

## 2.1 The problem

A modern phone photo is 3 MB or more. A website needs small versions, and a phone photo also carries hidden data (EXIF) that can reveal where it was taken. Resizing needs real CPU time, so three things must be avoided:

1. making the person who uploads wait while the image is resized;
2. falling over when many photos arrive at once;
3. paying for servers when nobody is uploading.

## 2.2 What the brief asked for

| Requirement | How PixelPipe meets it |
|---|---|
| S3 upload event to an SQS queue, with a dead-letter queue | S3 event notification to `pixelpipe-<env>-jobs`; redrive to `pixelpipe-<env>-jobs-dlq` after 3 failed receives |
| Containerised worker on ECS Fargate polls SQS and writes thumbnails to S3 | Python worker in a Docker image, long-polling, writes three WebP sizes to a separate thumbnails bucket |
| Scale the ECS service on `ApproximateNumberOfMessagesVisible` | CloudWatch alarm on that metric drives step scaling, 0 to 10 tasks |
| Store metadata in DynamoDB | One item per image, written with a conditional write |
| Provision with Terraform and deploy the worker via CI | Terraform modules for all infrastructure; GitHub Actions builds, scans and rolls out the worker |
| Deliverables | Architecture diagram, IaC, worker code, scaling evidence under load, README (all in the repository) |

## 2.3 Design principles used throughout

- **Decouple with a queue.** The upload path and the processing path never talk to each other directly.
- **Assume failure.** Messages can be delivered twice, workers can die, files can be corrupt, releases can be broken. Each case has a defined, tested answer.
- **Least privilege.** Every identity can do only what it needs, on exactly the resources it needs.
- **Everything as code.** Nothing is created by clicking in the console; the environment can be rebuilt on demand.
- **Prove it.** Every claim in this document is backed by a test, a measurement, or an evidence file in the repository.

# 3. Architecture overview

![Diagram 1: the complete architecture. Numbers 1 to 6 are the data-flow steps.](architecture.png)

## 3.1 The components and why each one is there

| Component | What it is | Why it is used here |
|---|---|---|
| **Amazon S3 (uploads)** | Encrypted object storage for the original photos | Cheap, durable, and it can emit an event the moment an object arrives |
| **Amazon SQS (jobs queue)** | A message queue, standard type, with long polling | Absorbs bursts, retries failures, and its depth is the signal we scale on |
| **SQS dead-letter queue** | A second queue that receives messages that failed 3 times | Stops a bad file from retrying forever and raises an alarm |
| **Amazon ECS on AWS Fargate** | Runs the worker container without managing servers | Containers suit CPU-heavy image work; Fargate scales them with no servers to patch |
| **Fargate Spot** | Spare AWS capacity at up to about 70% lower price | Workers are safe to interrupt because unfinished messages reappear on the queue |
| **Amazon ECR** | Private registry holding the worker image | Immutable tags and scan-on-push give a trustworthy artifact |
| **Amazon S3 (thumbnails)** | A separate bucket for the outputs | A different bucket makes an infinite trigger loop impossible |
| **Amazon DynamoDB** | Key-value table, on-demand billing, point-in-time recovery | One small record per image; the conditional write gives idempotency |
| **Application Auto Scaling + CloudWatch alarms** | Control loop that sets the task count | Reacts to real demand (queue depth), not to CPU |
| **AWS KMS** | One customer-managed encryption key with rotation | Encrypts S3, SQS, DynamoDB, SNS and CloudWatch Logs |
| **Amazon VPC** | Private network, 2 availability zones, no NAT | Workers have no public IP and no inbound access |
| **VPC endpoints** | Private doors to S3, DynamoDB, ECR, Logs, SQS and SSM | Traffic never crosses the internet |
| **AWS Lambda + API Gateway** | The web API and the web page | Issues upload permissions, reads results, shows live status |
| **Amazon CloudWatch + SNS** | Logs, metrics, dashboard, alarms, email | The system reports on itself |
| **AWS IAM + OIDC** | Roles and short-lived tokens | No stored credentials anywhere |
| **Terraform + GitHub Actions** | Infrastructure as code and CI/CD | Repeatable, reviewable, testable changes |

# 4. What happens to one photo, step by step

![Diagram 2: the life of one photo. Time runs downward; numbers match the steps below.](diagrams/02-sequence.png)

Each step below says **what happens**, **how it happens technically**, and **where you can see it**.

### Step 1. The browser asks for permission to upload

- **What:** the web page asks the API for permission to upload a file.
- **How:** `POST /api/upload-url` with the file name, type and size, and the access code in the `x-demo-code` header. The Lambda checks the code (constant-time comparison), checks the extension (`.jpg`, `.jpeg`, `.png`, `.webp`), and generates a **presigned POST**: a short-lived, single-use upload slip for exactly one object key such as `web/20261213142738-170bffe4/photo.jpg`. The slip carries conditions: content type must match, size must be between 1 byte and 10 MB, and it expires in 5 minutes.
- **See it:** CloudWatch Logs for the Lambda `pixelpipe-dev-api`; API Gateway access log.

### Step 2. The API returns the slip

- **What:** the browser receives the upload address and the signed form fields.
- **How:** the Lambda never sees the image bytes. This keeps the API tiny and avoids the 6 MB API Gateway payload limit.

### Step 3. The browser uploads directly to S3

- **What:** the file goes straight from the browser to the uploads bucket.
- **How:** a multipart form `POST` to S3 with the signed fields and the file as the **last** field (an S3 requirement). S3 verifies the signature and the conditions; a tampered content type returns 403 (tested). The bucket requires TLS, blocks public access, and encrypts the object with the KMS key.
- **See it:** S3 console, bucket `pixelpipe-uploads-dev-<account-id>`, under `web/`.

### Step 4. S3 announces the new file

- **What:** S3 sends an event to the SQS queue.
- **How:** an S3 event notification (`s3:ObjectCreated:*`) is configured for each image suffix (lower and upper case, because phones produce `.JPG`). The queue policy allows only S3, only from this bucket (`aws:SourceArn`) and this account. The KMS key policy lets S3 encrypt the message; without that statement delivery silently fails.
- **See it:** SQS console, queue `pixelpipe-dev-jobs`, "Messages available" rises by one.

### Step 5. A worker picks up the job

- **What:** a worker container takes the message.
- **How:** the worker long-polls SQS (waits up to 20 seconds, receives up to 10 messages). The message becomes invisible to other workers for the **visibility timeout** (180 seconds). If the worker finishes it must delete the message; if not, the message reappears.
- **See it:** ECS console, the running task; CloudWatch Logs, group `/ecs/pixelpipe-dev-worker`.

### Step 6. The worker downloads the original

- **What:** the worker reads the image from the uploads bucket.
- **How:** `GetObject` using the **task role**, which allows reading only `uploads/*` of this one bucket. Before that, it checks the event: it ignores S3 test events, events from any other bucket, and anything that is not an `ObjectCreated` event, and it checks DynamoDB for an existing `DONE` record (duplicate delivery).

### Step 7. The worker does the actual work

- **What:** it validates, reads and discards metadata, rotates, resizes and re-encodes.
- **How:** with the Pillow library: it opens and fully decodes the image (corrupt files fail here), enforces a 100-megapixel limit against decompression bombs, **reads the EXIF block** to record whether GPS, camera and capture time were present, applies the EXIF rotation so photos are not sideways, then creates three copies with the long side at 150, 400 and 800 pixels (never enlarging a small image) and saves each as WebP at quality 80. Pillow writes metadata only if asked to, so the new files contain none of the original's EXIF.
- **See it:** the "journey" section of the comparison view on the web page shows "resized in N ms".

### Step 8. The worker stores the results

- **What:** the outputs and a description are written to the thumbnails bucket.
- **How:** first `meta.json` (original resolution, bytes and format; what metadata it contained; each output's dimensions and bytes; processing time; worker id), then the three `.webp` files. The key layout is `web/<timestamp>-<id>/<name>/150.webp`, `400.webp`, `800.webp`, `meta.json`. Writing the description first means the page can list an image only after its sizes exist.
- **See it:** S3 console, bucket `pixelpipe-thumbs-dev-<account-id>`.

### Step 9. The worker records the image in DynamoDB

- **What:** one item per image.
- **How:** a `PutItem` with `ConditionExpression = attribute_not_exists(image_id)`. The key is `bucket/key#etag`, so the same file delivered twice produces one record. If the condition fails, another worker already did it, which counts as success. The item holds source key, sizes, dimensions, bytes, `gps_found`, per-output sizes, processing time and the worker task id.
- **See it:** DynamoDB console, table `pixelpipe-dev-images`, "Explore table items".

### Step 10. The worker deletes the message

- **What:** the job is finished.
- **How:** `DeleteMessage` is called **only now**. Everything before this point can fail and be retried safely.
- **See it:** SQS "Messages available" and "in flight" return to zero.

### Steps 11 to 13. The page shows the result

- **What:** the web page lists the finished images and the comparison.
- **How:** every few seconds the page calls `GET /api/images`. The Lambda lists the thumbnails bucket, reads each `meta.json`, and returns the original, each output, the metadata that was removed and the timings, with **presigned download links valid for 15 minutes** (so the buckets stay private). The page redraws the gallery and the before/after slider.

# 5. The worker in detail

![Diagram 3: the worker's decision flow.](diagrams/03-worker-flow.png)

## 5.1 Code layout

| File | Responsibility |
|---|---|
| `worker/app/main.py` | The polling loop, message handling, SIGTERM handling, heartbeat, notifications |
| `worker/app/processor.py` | Pure image logic: decode, read metadata, rotate, resize, encode. Easy to unit test |
| `worker/app/store.py` | S3 and DynamoDB access, `meta.json` building, the conditional write |
| `worker/app/config.py` | Reads settings from environment variables (thumbnail sizes come from SSM Parameter Store) |
| `worker/app/logs.py` | Structured JSON logs and CloudWatch Embedded Metric Format (EMF) metrics |
| `worker/app/health.py` | The container health check (`python -m app.health`) |
| `worker/Dockerfile` | Slim Python 3.12 image, non-root user, no build tools |

## 5.2 Behaviours that matter, and why

| Behaviour | How it works | Why it matters |
|---|---|---|
| **Long polling** | `WaitTimeSeconds = 20` | Fewer empty requests, lower cost, faster pickup |
| **Delete only after success** | The message is deleted after the thumbnails and the DynamoDB write | A crash at any point leaves the message to be retried |
| **Idempotent writes** | Conditional put keyed on `bucket/key#etag` | SQS can deliver twice; a repeat changes nothing |
| **Failures are left on the queue** | On an error the worker logs it, emits `ProcessingErrors`, and does not delete | After 3 failed receives the message moves to the DLQ |
| **Graceful shutdown** | On SIGTERM the worker finishes the current image, hands unstarted messages back (visibility 0) and exits; `stopTimeout` is 120 s | Safe for deployments, scale-in and Spot interruption |
| **Health check** | The loop touches `/scratch/heartbeat`; the container health check fails if it is older than 180 s | A hung worker is replaced automatically |
| **Metrics** | EMF lines `ImagesProcessed`, `ProcessingLatencyMs`, `ProcessingErrors` to CloudWatch (namespace `PixelPipe`) | Dashboard and alarms with no extra agent |
| **Container hardening** | Non-root user, read-only root filesystem, one writable `/scratch` volume | Limits what a compromised container could do |

# 6. Scaling

![Diagram 4: the feedback loop that makes the worker count follow the queue.](diagrams/04-scaling-loop.png)

## 6.1 How scaling works

1. SQS reports `ApproximateNumberOfMessagesVisible` (waiting) and `ApproximateNumberOfMessagesNotVisible` (in flight) once a minute.
2. The alarm **backlog-high** fires when waiting is at least 1. A **step-scaling policy** then sets an **exact** task count from the backlog:

| Backlog (messages waiting) | Tasks |
|---|---|
| 1 or more | 1 |
| 50 or more | 3 |
| 200 or more | 6 |
| 500 or more | 10 (the maximum) |

These are the dev values; prod uses 2, 4, 7 and 10 and keeps at least one worker running.

3. Application Auto Scaling updates the ECS service's desired count (0 to 10 in dev).
4. ECS starts tasks. The capacity strategy places one task on regular Fargate (the base) and the rest on **Fargate Spot** in a 3 to 1 ratio.
5. A new task pulls its image through the ECR endpoints, reads its configuration from SSM, passes the health check and starts polling.
6. **Scale-in:** the alarm **backlog-empty** fires only when *waiting plus in-flight* has been zero for 5 minutes in a row. It then sets the count back to the minimum (0 in dev, 1 in prod).

## 6.2 Design decisions

- **Why queue depth and not CPU?** CPU is near zero while tasks are still starting and lags the real backlog. Queue depth is the actual demand.
- **Why include in-flight messages when scaling in?** Messages being processed are not "visible". Scaling in on "visible = 0" alone would stop workers that are busy.
- **Why exact capacity?** The task count becomes a deterministic function of the backlog, which is easy to explain and test.
- **Why Spot?** Up to about 70% cheaper. An interrupted task gets SIGTERM, finishes its image and hands back the rest; anything unfinished reappears on the queue.
- **A small burst may never scale.** One worker clears roughly 100 to 150 small images a minute, which is faster than the alarm can react. We observed this: a 162-message burst was drained by a single worker in under 90 seconds, and the alarm only raised the count to 3 after the queue was already empty, so the count dropped straight back. Scaling pays off when the backlog outlasts the reaction time, which is why the demo burst defaults to 500 images (up to 1000).
- **Trade-off, stated honestly:** the reaction takes 1 to 3 minutes because SQS metrics are per minute and alarms need an evaluation period. Scale-from-zero adds container start-up time. Dev can keep one warm worker (`min_tasks = 1`) for instant results.

## 6.3 Measured behaviour (1000-image burst, live system)

| Time (UTC) | Queue waiting | Workers |
|---|---|---|
| 12:29 | 1006 | 0 (alarm fires) |
| 12:30 | 1006 | 1 running |
| 12:32 | 466 | 8 running, desired 10 |
| 12:33 | 342 | 10 running (cap) |
| about 12:35 | 0 | queue drained (about 6 minutes in total) |
| about 12:47 | 0 | scaled back to 0 |

The graph is `docs/evidence/scaling-report.png`, rebuilt from CloudWatch metrics.

# 7. Reliability and failure handling

![Diagram 5: three failure cases and how each is handled.](diagrams/05-failure-handling.png)

## 7.1 Case A: a corrupt photo (the "poison pill")

The worker cannot decode the file, so it logs the error and leaves the message. The message becomes visible again after 180 seconds and fails again; after the third failed receive SQS moves it to the dead-letter queue (retained 14 days). The alarm `dlq-not-empty` goes to ALARM and the SNS topic sends an email. **Verified live:** three attempts exactly 3 minutes apart, the message in the DLQ, the alarm in ALARM and the SNS action executed. The runbook (`docs/runbook.md`) explains how to inspect the message and redrive the queue once the cause is fixed.

## 7.2 Case B: a worker dies mid-job

A crash, a Spot interruption, a scale-in or a deliberate kill all end the same way: the message was never deleted, so it reappears after the visibility timeout and another worker finishes it. The conditional write makes a repeat harmless. **Verified live:** two workers were stopped in the middle of an 800-image burst; ECS started replacements; afterwards DynamoDB held 1812 items and S3 held 5430 thumbnails, exactly the expected counts.

## 7.3 Case C: a bad release

A deployment of a deliberately broken image (`BROKEN=true` makes the container exit at start) was rolled back by ECS itself. The service uses a rolling update (minimum 100% healthy, maximum 200%) with the **deployment circuit breaker** and **alarm-based rollback**. **Verified live:** deployed at 13:06:38, rolled back and stable at 13:10:02, with no human action. CI adds a post-deploy **smoke test** because, with workers at zero, "service stable" alone proves nothing.

## 7.4 Other protective measures

- Maximum receive count 3 and visibility timeout 180 s (about six times the typical processing time).
- Point-in-time recovery on the DynamoDB table; versioning on the buckets.
- The container health check replaces hung tasks; the service keeps the desired count.
- Alarms for old messages, error spikes and running at the cap.

# 8. Security

![Diagram 7: who may do what.](diagrams/07-security-model.png)

| Area | Control |
|---|---|
| **Identity** | Separate **execution role** (used by the ECS agent: pull image, write logs, read two SSM parameters, decrypt) and **task role** (used by the code: this queue, `uploads/*`, `thumbnails/*`, this table, this key). Policies list exact ARNs; the few actions AWS cannot scope to a resource (for example `ecr:GetAuthorizationToken` and `ecs:RegisterTaskDefinition`) are the only exceptions. The web Lambda has its own narrow role |
| **CI credentials** | GitHub Actions uses OIDC and short-lived tokens. The trust policy pins the exact repository (owner and repository IDs) and either `pull_request` (read-only plan role) or a named environment (deploy role). The deploy role can only push an image, update one service and pass two roles. No access keys exist anywhere |
| **Encryption** | One customer-managed KMS key (rotation on) for S3, SQS, DynamoDB, SNS and CloudWatch Logs. TLS-only bucket and queue policies |
| **Network** | Workers run in private subnets with no public IP. The security group has no inbound rules and allows outbound 443 only to the VPC endpoints and the S3 and DynamoDB prefix lists. No NAT gateway |
| **Data privacy** | All metadata (GPS, camera, capture time) is removed from every output; the web page shows exactly what was found and removed |
| **Secrets and config** | SSM Parameter Store SecureString (web access code, thumbnail sizes, webhook token). Nothing hard-coded |
| **Web front end** | Access code required for every API call (constant-time compare); API throttling (10 requests per second, burst 20); burst capped at 1000; strict Content-Security-Policy, HSTS, nosniff; only three static files can be served; uploads limited to image types and 10 MB by the signed policy |
| **Supply chain** | Trivy fails the build on CRITICAL vulnerabilities with a fix (it caught a real Pillow CVE during this project); ECR scan on push and immutable tags; Dependabot; Checkov on all Terraform |
| **Container** | Non-root user, read-only root filesystem, slim base image |

# 9. Infrastructure as code

## 9.1 Structure

| Path | Purpose |
|---|---|
| `infra/bootstrap` | One-time stack: the S3 bucket holding Terraform state (versioned, encrypted, TLS-only) |
| `infra/shared` | Account-level: the ECR repository, the GitHub OIDC provider and CI roles, the budget alert |
| `infra/modules/network` | VPC, subnets, gateway and interface endpoints, security groups |
| `infra/modules/storage` | The KMS key and both buckets (policies, lifecycle, encryption) |
| `infra/modules/queue` | The queue, the DLQ, the queue policy and the S3 notification |
| `infra/modules/data` | The DynamoDB table |
| `infra/modules/compute` | ECS cluster, task definition, service, IAM roles, autoscaling, SSM parameters |
| `infra/modules/observability` | SNS topic, alarms, dashboard |
| `infra/modules/frontend` | API Gateway, Lambda, access code, seed photos (enabled per environment) |
| `infra/envs/dev`, `infra/envs/prod` | The same modules with different values (`terraform.tfvars`) |

## 9.2 Key practices

- **Remote state** in S3 with native locking (`use_lockfile`), separate state per environment.
- **Environment parity:** dev and prod call identical modules; only the values differ (task size, retention, minimum workers, frontend on or off).
- **Everything tagged** through provider `default_tags` (Project, Environment, Owner, CostCenter, ManagedBy).
- **The service ignores drift it should not own:** CI owns the task-definition revision and autoscaling owns the task count.
- **Reproducible:** `terraform destroy` removed 70 resources in 2 min 29 s; `terraform apply` rebuilt all 70 from empty in 1 min 44 s, and the smoke test passed.

## 9.3 Dev and prod differences

| Setting | Dev | Prod |
|---|---|---|
| Worker size | 0.5 vCPU, 1 GB | 1 vCPU, 2 GB |
| Minimum workers | 0 (scale to zero) | 1 (always one warm) |
| Log retention | 7 days | 30 days |
| Raw uploads kept | 30 days | forever |
| Buckets force-destroyed on `destroy` | yes | no |
| Web front end | on | off |

# 10. CI/CD

![Diagram 6: from a code change to a running release.](diagrams/06-cicd-pipeline.png)

## 10.1 On every pull request

Five checks run, and `main` is protected so changes need a pull request: lint and unit tests (ruff, pytest with moto fakes for S3, SQS and DynamoDB), the web UI test (a headless DOM), Terraform checks (format, validate, tflint, Checkov), an image build with a Trivy vulnerability scan, and a Terraform plan posted as a comment (using a read-only OIDC role and no state lock).

## 10.2 On merge to main

1. **test** again.
2. **build:** build the Docker image, scan it (CRITICAL findings fail the build), push to ECR with an **immutable tag equal to the git commit SHA**, and record the **image digest**.
3. **deploy-dev:** clone the latest task definition with the new image digest, register it, update the service (rolling, circuit breaker), wait for it to settle.
4. **smoke test:** upload one image and require three thumbnails and a `DONE` item. If anything fails, the previous task definition is redeployed.
5. **approval gate:** a GitHub Environment named `prod` with a required reviewer.
6. **deploy-prod:** the same image digest (build once, deploy many).

A separate **manual rollback** workflow can redeploy any earlier image. Infrastructure changes (`terraform apply`) are run by a person, not by CI, so the CI role can never create or change infrastructure.

# 11. Monitoring and observability

| Signal | Where | What it tells you |
|---|---|---|
| **Dashboard** `pixelpipe-dev` | CloudWatch | Six widgets: queue waiting and in flight; running and desired tasks; oldest message age and DLQ depth; processing latency p50 and p95; images processed and errors; CPU and memory |
| **Structured logs** | CloudWatch Logs `/ecs/pixelpipe-dev-worker` | One JSON line per event, searchable in Logs Insights |
| **Custom metrics** | EMF, namespace `PixelPipe` | `ImagesProcessed`, `ProcessingLatencyMs`, `ProcessingErrors` |
| **Alarms** | CloudWatch, notify by SNS email | `dlq-not-empty`, `oldest-message-age` (over 300 s), `worker-errors` (5 in 5 minutes), `tasks-at-max` (10 minutes at the cap), plus the scaling alarms and the deployment-error alarm |
| **Container health** | ECS | Heartbeat-based health check; unhealthy tasks are replaced |
| **Live page** | The web UI | Queue, workers, failed count, a 3-minute chart, lifetime totals |

A useful Logs Insights query:

```
fields @timestamp, message, image_id, duration_ms
| filter message = "image processed"
| sort @timestamp desc | limit 20
```

# 12. The web front end

## 12.1 What it shows

The page was designed to make the use case visible:

- a **hero** with lifetime totals read from DynamoDB (images processed, data in versus out, storage saved, GPS locations removed, average time);
- a **live pipeline diagram** (Upload, SQS, ECS workers, Results) with animated flow and live numbers, and a **chart** of queue depth and running workers over the last 3 minutes;
- a **guided demo**, drag-and-drop **upload**, a **sample photo** button (a real 4000 x 3000 photo with GPS and iPhone camera data) and a **burst** button (50 to 1000 images) that makes the workers scale;
- **original versus thumbnails** for every image: a draggable before/after slider, resolution and file size, the three outputs at true pixel size, size bars, the metadata removed, and the journey of the image (uploaded, queue wait, resize time, stored);
- dark and light themes, mobile layout, and a "How it works" section with the architecture diagram.

## 12.2 How it is built

The page is plain HTML, CSS and JavaScript (no build step), served by the same Lambda that provides the API, behind an API Gateway HTTP API over HTTPS.

| Route | Purpose |
|---|---|
| `GET /` (and `/app.js`, `/styles.css`) | The page itself (no code needed) |
| `POST /api/upload-url` | Presigned POST for one image (types and size restricted, 5 minutes) |
| `GET /api/images` | Newest processed images with comparison data and 15-minute links |
| `GET /api/status` | Queue depth, in flight, DLQ, ECS running, desired and pending |
| `GET /api/summary` | Lifetime totals from DynamoDB |
| `POST /api/sample` | Copies the bundled GPS photo into the upload prefix |
| `POST /api/burst` | Copies a bundled photo 1 to 1000 times to demonstrate scaling |

A design note: the first plan was a private S3 bucket behind CloudFront. A new AWS account must be verified before CloudFront resources can be created, so the page is served from the Lambda instead (recorded in ADR 0006). The CloudFront variant remains a drop-in replacement.

# 13. Cost

All figures use Singapore on-demand prices from the AWS Price List API (queried 2026-12-13); full detail is in `docs/cost-estimate.md`.

| Item | Price |
|---|---|
| Fargate | $0.05056 per vCPU-hour, $0.00553 per GB-hour (dev worker $0.0308 per hour) |
| Interface VPC endpoint | $0.013 per endpoint per AZ per hour |
| NAT gateway (alternative) | $0.059 per hour |
| SQS | $0.40 per million requests |
| DynamoDB on-demand | $0.71 per million writes |

- **Demo day (dev):** about $1.50 to $2 in total, and $0 after `terraform destroy`.
- **10,000 images a day:** about $7.70 a month of worker compute on-demand (less on Spot).
- **Honest trade-off:** five interface endpoints across two AZs cost about $95 a month if left on, against about $43 for one NAT gateway. We chose endpoints for the security posture and run non-production only while in use; a long-running production can switch to NAT (`egress_mode = "nat"`). See ADR 0004.
- **Levers used:** scale to zero, Spot, on-demand DynamoDB, lifecycle rules, log retention, free gateway endpoints, tags and a budget alert.

# 14. Testing and evidence

## 14.1 Automated tests

| Suite | Count | Covers |
|---|---|---|
| Worker (pytest, moto) | 14 | resize, EXIF stripping and orientation, corrupt files, duplicates, SIGTERM release, `meta.json`, health, config |
| Web API (pytest, moto) | 14 | access control, presigned POST rules, gallery and comparison data, status, burst, sample, summary, static pages |
| Web UI (headless DOM) | 38 | live status, pipeline diagram states, chart, upload form order, gallery, slider, chips, journey, guided steps, validation, theme |
| Live end-to-end (`scripts/web_e2e.py`) | 24 | the real site over HTTPS, including proof from downloaded bytes |
| Static analysis | Checkov 298 passed, 0 failed | all Terraform (20 documented skips) |

## 14.2 Live results

| Test | Result |
|---|---|
| Smoke test | 1 image produces 3 thumbnails and a DynamoDB item marked DONE |
| Original versus thumbnails | 4000 x 3000, 2.91 MB original with GPS and camera data, becomes 150 px (2.4 KB), 400 px (12.9 KB) and 800 px (29.5 KB). The original really contains EXIF, GPS and "iPhone 15 Pro"; the 800 px output has none; the downloaded size equals the reported size |
| 1000-image burst | scaled 0 to 10 in about 3 minutes, drained in about 6, back to 0 after |
| Chaos (2 workers killed mid-burst) | nothing lost: 1812 items, 5430 thumbnails |
| Poison image | 3 attempts, DLQ, alarm, SNS action executed |
| Bad release | automatic rollback in about 3.5 minutes |
| Destroy and rebuild | 70 resources removed in 2 min 29 s, rebuilt in 1 min 44 s, smoke test passes |

The evidence files are in `docs/evidence/` and the measured numbers in `docs/evidence/*.md`.

# 15. Problems found and how they were solved

These are real issues met while building and testing; each is a good illustration of how the design behaves in practice.

| # | Problem | Cause | Fix |
|---|---|---|---|
| 1 | CI could not assume its AWS role | GitHub changed the OIDC subject to include immutable owner and repository IDs | Trust policy updated to the exact subject (stricter than before) |
| 2 | Tasks were killed every two minutes | The non-root, read-only container could not write its heartbeat into a root-owned `/tmp` mount, so the health check failed | A dedicated `/scratch` volume owned by the worker user |
| 3 | Trivy failed the build | A CRITICAL Pillow vulnerability with a fix available | Upgraded Pillow and pip; the scan gate worked as intended |
| 4 | A broken release would go unnoticed at zero workers | "Service stable" with no tasks proves nothing | Post-deploy smoke test and automatic rollback; the rollback demo uses at least one task |
| 5 | The smoke test was denied | It needed `HeadObject`, which least privilege rightly withholds | Take the ETag from the upload response instead of widening the role |
| 6 | Deploys lost Terraform changes | The deploy script cloned the service's current revision, not the latest | Clone the latest revision of the family; deregister hand-made broken revisions |
| 7 | CloudFront could not be created | New AWS accounts must be verified first | The Lambda serves the page (ADR 0006) |
| 8 | The burst copy was denied | The seed object carries Terraform default tags, so `CopyObject` needed tagging permissions | `TaggingDirective=REPLACE` instead of a broader role |
| 9 | A 99.5% saving displayed as "100%" | Rounding | One decimal place at the top end |
| 10 | An open page would go blank after 15 minutes | Signed image links expire | The gallery re-renders before they expire |

# 16. How to run, demonstrate and remove it

## 16.1 Build

```
make bootstrap                              # one time: Terraform state bucket
make shared ALERT_EMAIL=you@example.com     # one time: ECR, OIDC roles, budget
make up ENV=dev IMAGE_TAG=<ecr tag> ALERT_EMAIL=you@example.com
make web-url ENV=dev                        # prints the page address and access code
```

A rebuilt environment creates a new SNS subscription: confirm the email again.

## 16.2 Demonstrate (about 8 minutes)

1. Show the architecture diagram and the live pipeline on the page.
2. Click **Process sample photo**; follow the message through S3, SQS, ECS, S3 and DynamoDB in the console.
3. Open the finished image and drag the slider: same picture, about 99% fewer bytes, private data removed.
4. Click **Send burst** and watch the chart, the ECS running count and the SQS queue.
5. Show the dead-letter queue, the alarm and the earlier alarm email.
6. Show the repository, the green checks and the rollback evidence.

## 16.3 Remove

```
make down ENV=dev
```

This removes all dev resources (the shared stack, with the state bucket, ECR repository, OIDC roles and budget, is kept on purpose). Then check Tag Editor for `Project=pixelpipe`.

# 17. Mapping to the evaluation criteria

| Criterion (marks) | Where it is addressed | Evidence |
|---|---|---|
| Problem understanding and architecture design (8) | Sections 2, 3; Well-Architected table and 6 ADRs | `docs/architecture.png`, `docs/well-architected.md`, `docs/adr/` |
| Correct implementation of AWS services (12) | Sections 3 to 7, 12 | smoke test, burst, chaos, `web_e2e.py` (24 checks) |
| Infrastructure as code and automation (10) | Section 9 | modules, dev and prod, remote state, destroy and rebuild in 2m29s and 1m44s |
| CI/CD pipeline and deployment strategy (10) | Section 10; rolling deploy with circuit breaker | green pipeline runs, rollback evidence |
| Security and DevSecOps practices (8) | Section 8 | OIDC roles, exact-ARN policies, KMS, scans, Trivy catching a CVE |
| Monitoring, logging and reliability (7) | Sections 7 and 11 | dashboard, alarms and email, chaos and poison tests, health check |
| Cost awareness and resource hygiene (3) | Section 13 | price-based estimate, tags, budget, destroy |
| Documentation and version control (5) | This document, README, ADRs, runbook | PR history (15 and counting), conventional commits, tagged releases, protected `main` |
| Demonstration and viva (7) | Section 16; `docs/viva-prep.md` | live site, rehearsed script, question bank |

# 18. Limitations and future work

- **Cold start:** with workers at zero, the first image waits 1 to 3 minutes. A warm minimum trades a small cost for speed.
- **Scaling signal:** scaling on backlog per task (queue depth divided by running tasks) would be smoother than the step table.
- **CloudFront and WAF:** once the account is verified, serve the page from CloudFront with an origin access control and add a web application firewall.
- **User accounts:** the demo uses a shared access code; a production service would use real user authentication.
- **Redrive:** DLQ redrive is a documented manual step; it could be automated.
- **Single region:** multi-region replication was out of scope.

# 19. Glossary

| Term | Meaning |
|---|---|
| **Idempotent** | Doing the same operation twice has the same effect as doing it once |
| **Visibility timeout** | How long SQS hides a received message from other workers while one worker processes it |
| **Dead-letter queue (DLQ)** | A holding queue for messages that failed too many times |
| **Long polling** | Waiting on the server for a message instead of asking repeatedly |
| **Fargate / Fargate Spot** | Run containers without managing servers / at a lower price using spare capacity |
| **Presigned POST** | A time-limited, single-use permission, generated by a trusted service, that lets a browser upload one specific file straight to S3 |
| **EXIF** | Metadata inside a photo: camera model, capture time, GPS location |
| **OIDC** | A standard that lets GitHub prove its identity to AWS with a short-lived token instead of a stored password |
| **Circuit breaker (ECS)** | A deployment safeguard that stops and rolls back a release when new tasks keep failing |
| **Terraform state** | The record of which real resources Terraform created, stored in S3 |
| **EMF** | CloudWatch Embedded Metric Format: metrics written as log lines |

# Appendix A. Repository layout

```
worker/          Python worker, Dockerfile and tests
frontend/        web page (site/), API Lambda (lambda/), UI test (test/), seed photos (seed/)
infra/           Terraform: bootstrap, shared, modules/, envs/dev, envs/prod
scripts/         smoke test, load test, chaos, poison, web end-to-end test, deploy and rollback helpers
.github/         workflows (PR checks, deploy, manual rollback) and Dependabot
docs/            architecture, ADRs, runbook, cost, evidence, viva prep, this document, diagram generators
```

# Appendix B. Architecture decision records

| ADR | Decision |
|---|---|
| 0001 | SQS between S3 and the worker, not direct invoke or EventBridge |
| 0002 | ECS Fargate workers, not Lambda |
| 0003 | Fargate Spot, scale to zero, exact-capacity step scaling |
| 0004 | Private subnets with VPC endpoints, NAT as a switch |
| 0005 | CI deploys the worker; Terraform provisions the infrastructure |
| 0006 | Web page served by API Gateway and Lambda, not CloudFront |

# Appendix C. Data model

**DynamoDB item (table `pixelpipe-<env>-images`, key `image_id` = `bucket/key#etag`):** `source_bucket`, `source_key`, `etag`, `status`, `sizes`, `output_keys`, `width`, `height`, `bytes`, `original_format`, `exif_found`, `gps_found`, `variants` (size, width, height, bytes), `processed_at`, `worker_task_id`, `duration_ms`.

**`meta.json` (next to the thumbnails):** `original` (width, height, bytes, format), `variants` (size, width, height, bytes, key), `exif` (found, gps, camera, taken), `processing_ms`, `worker`, `processed_at`, `source_key`.
