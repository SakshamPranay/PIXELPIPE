"""Operations diagrams: scaling loop, failure handling, CI/CD, security (imported by build_diagrams.py)."""

import importlib.util
from pathlib import Path

import matplotlib.pyplot as plt

_spec = importlib.util.spec_from_file_location("bd", Path(__file__).with_name("build_diagrams.py"))
bd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bd)
C, canvas, box, zone, arrow, num, note, save = bd.C, bd.canvas, bd.box, bd.zone, bd.arrow, bd.num, bd.note, bd.save


def path(ax, pts, color="#777", lw=1.7, dashed=False, head=True):
    """Orthogonal connector through the given points, arrow head on the last segment."""
    xs, ys = zip(*pts[:-1])
    ax.plot(xs + (pts[-1][0],), ys + (pts[-1][1],), color=color, lw=lw, ls="--" if dashed else "-", zorder=5)
    if head:
        arrow(ax, pts[-2], pts[-1], color=color, lw=lw, dashed=dashed)


# =====================================================================================================
# 4. Autoscaling control loop
# =====================================================================================================
def scaling():
    fig, ax = canvas(17, 10.6, 170, 102, "Diagram 4: how the number of workers follows the queue",
                     "A feedback loop: the queue depth is measured, alarms decide, Application Auto Scaling sets the task count, ECS starts or stops tasks.")
    box(ax, 4, 70, 30, 16, "SQS jobs queue\n\nApproximateNumberOf\nMessagesVisible (waiting)\nMessagesNotVisible (in flight)\nreported every 1 minute", C["sqs"], size=8.3)
    box(ax, 46, 78, 38, 9, "Alarm  backlog-high\nvisible >= 1 for 1 minute", C["mon"], size=8.8)
    box(ax, 46, 66, 38, 11, "Alarm  backlog-empty\n(visible + in flight) = 0\nfor 5 minutes in a row", C["mon"], size=8.8)
    arrow(ax, (34.5, 82), (45.5, 82.5))
    arrow(ax, (34.5, 76), (45.5, 71.5))
    num(ax, 40, 84.5, 1)
    box(ax, 98, 76, 46, 12, "Step-scaling policy: scale OUT\nsets an EXACT task count from the backlog\ncooldown 60 s", C["ecs"], size=8.4)
    box(ax, 98, 61, 46, 11, "Step-scaling policy: scale IN\nsets the task count to the minimum\n(0, or 1 in prod); cooldown 300 s", C["ecs"], size=8.4)
    arrow(ax, (84.5, 82.5), (97.5, 82))
    arrow(ax, (84.5, 71), (97.5, 66.5))
    num(ax, 91, 85.3, 2)
    box(ax, 148, 60, 20, 30, "Backlog     tasks\n\n>= 1            1\n>= 50          3\n>= 200        6\n>= 500       10\n\nmax_tasks caps\nevery value", C["sec"], size=8.2, fill="#f1f3f5", tcolor="#222")
    arrow(ax, (144.6, 82), (147.4, 80), color="#777", dashed=True)
    box(ax, 98, 43, 46, 11, "Application Auto Scaling target\nECS service desired count\nmin 0 (dev) .. max 10", C["ecs"], size=8.6)
    path(ax, [(144.7, 82), (146.5, 82), (146.5, 48.5), (144.7, 48.5)], color="#444")          # scale out, around the right side
    arrow(ax, (121, 60.4), (121, 54.7), color="#444")                                           # scale in
    num(ax, 125.5, 57.6, 3)
    box(ax, 98, 27, 46, 11, "ECS service  (rolling deploys, circuit breaker)\ncapacity: 1 on-demand base task,\nthen Fargate Spot : on-demand = 3 : 1", C["ecs"], size=8.4)
    arrow(ax, (121, 42.4), (121, 38.7))
    num(ax, 125.5, 40.5, 4)
    zone(ax, 4, 6, 88, 38, "ECS Fargate tasks (private subnets, two AZs)", C["ok"], fill="#ebfbee")
    for i, x in enumerate((8, 31, 54, 76)):
        box(ax, x, 12, 14, 16, "worker\n" + ("task" if i < 3 else "..."), C["ecs"], size=8.5)
    ax.text(48, 33.5, "start: pull image through ECR endpoints, read config from SSM, pass the health check, then poll the queue", fontsize=8.0, ha="center", color="#1b5e20")
    arrow(ax, (97.4, 32.5), (92.8, 28), color=C["ecs"])
    note(ax, 48, 9.0, "stop: SIGTERM, finish the current image, hand back the rest (stopTimeout 120 s)", size=8.2, ha="center", color="#1b5e20")
    arrow(ax, (50, 44.6), (18, 69.4), color=C["sqs"], dashed=True, rad=-0.15)
    note(ax, 22, 57, "workers drain the queue,\nso the numbers fall", size=8.4, color=C["sqs"])
    num(ax, 29, 49, 5)
    box(ax, 98, 4, 70, 19, "What we measured on the live system\n0 to 1 worker in about 1 minute, 10-task cap in about 3 minutes (1000 images)\nqueue drained in about 6 minutes; scale-in to zero about 12 minutes later\nreaction takes 1 to 3 minutes: SQS metrics are per minute and\nalarms need an evaluation period", C["gold"], size=7.6, fill="#fff9db", tcolor="#5c4400", bold=False)
    save(fig, "04-scaling-loop.png")


# =====================================================================================================
# 5. Failure handling
# =====================================================================================================
def failures():
    fig, ax = canvas(17, 11.6, 170, 112, "Diagram 5: what happens when something goes wrong",
                     "Three failure cases: a bad file, a crashed or interrupted worker, and a bad release. None of them loses an image.")
    zone(ax, 3, 62, 164, 42, "A. A corrupt photo (the poison pill)   visibility timeout 180 s, maxReceiveCount 3", C["bad"], fill="#fff5f5")
    xs = [8, 40, 72, 104]
    labels = ["t = 0 s\nattempt 1\nworker receives it,\ncannot decode: logs the\nerror, does NOT delete", "t = 180 s\nattempt 2\nmessage is visible again,\nsame failure",
              "t = 360 s\nattempt 3\nsame failure", "t = 540 s\nreceive count exceeds 3:\nSQS moves it to the\ndead-letter queue"]
    cols = [C["ecs"], C["ecs"], C["ecs"], C["dlq"]]
    for x, t, c in zip(xs, labels, cols):
        box(ax, x, 72, 26, 20, t, c, size=8.2)
    for a, b in zip(xs[:-1], xs[1:]):
        arrow(ax, (a + 26.6, 82), (b - 0.6, 82))
        note(ax, (a + b + 26) / 2, 85, "invisible 180 s", size=7.8, color="#666", ha="center")
    box(ax, 136, 72, 28, 20, "Alarm dlq-not-empty\n(visible > 0) goes to ALARM\nSNS topic sends the email\n(confirmed on the live system)", C["mon"], size=8.2)
    arrow(ax, (130.6, 82), (135.4, 82))
    box(ax, 8, 65, 150, 5.2, "Next steps (runbook): read the message and the error in CloudWatch Logs, delete the bad file, or fix the bug and 'redrive' the DLQ back to the main queue", "#adb5bd", size=8.2, fill="#f8f9fa", tcolor="#333", bold=False)
    zone(ax, 3, 33, 164, 26, "B. A worker dies mid-job (crash, Spot interruption, scale-in, deliberate chaos test)", C["ecs"], fill="#fff9f2")
    box(ax, 8, 38, 34, 15, "Task stops while\nit holds a message", C["ecs"], size=8.5)
    box(ax, 52, 38, 34, 15, "The message was never\ndeleted, so it becomes\nvisible again after the\nvisibility timeout", C["sqs"], size=8.2)
    box(ax, 96, 38, 34, 15, "Another worker picks it up\nand finishes it; the\nconditional write makes\na repeat harmless", C["ok"], size=8.2)
    box(ax, 138, 38, 26, 15, "ECS starts a\nreplacement task\n(service desired count)", C["ecs"], size=8.2)
    arrow(ax, (42.6, 45.5), (51.4, 45.5)); arrow(ax, (86.6, 45.5), (95.4, 45.5)); arrow(ax, (130.6, 45.5), (137.4, 45.5), color="#777", dashed=True)
    note(ax, 85, 35.2, "Proved live: 2 workers killed mid-burst, 1812 DynamoDB items and 5430 thumbnails afterwards, nothing lost.", size=8.4, ha="center", color="#7c2d00")
    zone(ax, 3, 3, 164, 27, "C. A bad release (we deployed BROKEN=true on purpose)", C["net"], fill="#f3f9ff")
    items = [("New task definition\nregistered and\ndeployed (rolling,\n100% / 200%)", C["net"]), ("New tasks exit at\nstart; ECS counts\nfailed tasks", C["bad"]),
             ("Circuit breaker trips\nafter 3 failures:\n'tasks failed to start'", C["bad"]), ("Automatic rollback to\nthe last good revision;\nservice stable again", C["ok"]),
             ("CI also runs a smoke\ntest after each deploy,\nbecause at 0 tasks\n'stable' proves nothing", C["gold"])]
    x = 8
    for t, c in items:
        box(ax, x, 8, 29, 16, t, c, size=8.0)
        x += 31.5
    for i in range(4):
        arrow(ax, (8 + 29.6 + 31.5 * i, 16), (8 + 31.5 * (i + 1) - 0.6, 16))
    note(ax, 85, 5.2, "Measured: 13:06:38 deployed, rolled back by 13:10:02, about 3.5 minutes, with no human action.", size=8.4, ha="center", color="#0b3d66")
    save(fig, "05-failure-handling.png")


# =====================================================================================================
# 6. CI/CD
# =====================================================================================================
def cicd():
    fig, ax = canvas(17, 11.6, 172, 114, "Diagram 6: from a code change to a running release",
                     "GitHub Actions authenticates to AWS with short-lived OIDC tokens. There are no AWS keys in the repository.")
    box(ax, 3, 82, 22, 10, "Developer\nfeature branch", C["ci"], size=8.8)
    box(ax, 31, 82, 22, 10, "Pull request\nto protected main", C["ci"], size=8.8)
    arrow(ax, (25.6, 87), (30.4, 87)); num(ax, 28, 90.4, 1)
    zone(ax, 59, 58, 76, 46, "PR checks (all must pass)", C["net"], fill="#f3f9ff")
    for t, x, y in [("Lint + unit tests\n(ruff, pytest, moto)", 63, 88), ("Web UI test\n(headless DOM)", 99, 88),
                    ("Terraform: fmt, validate,\ntflint, Checkov", 63, 76), ("Image build +\nTrivy CVE scan", 99, 76)]:
        box(ax, x, y, 32, 9, t, C["net"], size=8.2)
    box(ax, 63, 62, 68, 10, "Terraform plan with a read-only OIDC role\n(no state lock), posted as a PR comment", C["net"], size=8.0)
    arrow(ax, (53.6, 87), (58.4, 87)); num(ax, 56, 90.4, 2)
    box(ax, 141, 82, 28, 10, "Merge to main\n(PR + checks required)", C["ci"], size=8.5)
    arrow(ax, (135.6, 87), (140.4, 87)); num(ax, 138, 90.4, 3)
    zone(ax, 3, 3, 166, 50, "Deploy workflow (on merge)   concurrency: one at a time", C["ecs"], fill="#fff9f2")
    flow = [("test\nruff + pytest", 5, C["net"]), ("build\ndocker build\nTrivy (CRITICAL fails)\npush to ECR\ntag = git SHA", 32.5, C["net"]),
            ("deploy-dev\nclone latest task def,\nnew image DIGEST,\nrolling update,\ncircuit breaker", 60, C["ecs"]), ("smoke test\nupload 1 image,\nexpect 3 thumbnails\n+ DynamoDB DONE", 87.5, C["gold"]),
            ("approval gate\nGitHub Environment\n'prod' reviewer", 115, C["ci"]), ("deploy-prod\nsame image digest\n(build once,\ndeploy many)", 142.5, C["ok"])]
    for t, x, c in flow:
        box(ax, x, 26, 24, 20, t, c, size=7.8)
    for i in range(len(flow) - 1):
        arrow(ax, (flow[i][1] + 24.5, 36), (flow[i + 1][1] - 0.5, 36))
    path(ax, [(155, 81.4), (155, 56), (17, 56), (17, 47)], color="#777", dashed=True)
    num(ax, 90, 56, 4)
    box(ax, 62, 6, 52, 14, "If deploy or smoke test fails:\nredeploy the previous task definition\n(automatic). Manual rollback workflow:\nre-deploy any earlier image digest", C["bad"], size=8.0)
    arrow(ax, (100, 25.6), (90, 20.6), color=C["bad"]); arrow(ax, (72, 25.6), (82, 20.6), color=C["bad"])
    box(ax, 6, 6, 50, 14, "Infrastructure changes (Terraform apply) are run by a\nperson with their own credentials, not by CI: the CI\nrole can only push an image and update one service", C["sec"], size=7.8, fill="#f1f3f5", tcolor="#222", bold=False)
    box(ax, 120, 6, 46, 14, "Dependabot keeps Python, Docker, Actions and\nTerraform providers current. Branch protection:\nno direct pushes, no force pushes to main", C["sec"], size=7.8, fill="#f1f3f5", tcolor="#222", bold=False)
    save(fig, "06-cicd-pipeline.png")


# =====================================================================================================
# 7. Security and trust boundaries
# =====================================================================================================
def security():
    fig, ax = canvas(17, 14.2, 172, 142, "Diagram 7: who may do what (trust boundaries)",
                     "Every arrow is allowed by an exact IAM statement or network rule; everything else is denied.")
    zone(ax, 3, 112, 80, 16, "Outside AWS", C["grey"], fill="#f8f9fa")
    ax.text(166, 106.6, "AWS account, region ap-southeast-1", fontsize=9.5, color=C["sec"], fontweight="bold", va="top", ha="right", zorder=2)
    box(ax, 7, 114, 30, 9, "Browser\n(needs the access code)", C["ci"], size=8.4)
    box(ax, 45, 114, 34, 9, "GitHub Actions\n(short-lived OIDC token)", C["ci"], size=8.4)
    zone(ax, 3, 3, 166, 106, "", C["sec"], fill="#fbfbfd")
    box(ax, 8, 88, 52, 14, "API Gateway + Lambda\nthrottled 10 req/s; access code checked in\nconstant time; strict CSP, HSTS; 3-file page whitelist", C["lam"], size=7.8)
    box(ax, 66, 88, 50, 14, "IAM roles for CI (OIDC)\nplan: read-only, pull requests only\ndeploy: ECR push, one service, pass 2 roles,\nsmoke-test access; no admin rights", C["sec"], size=7.6)
    box(ax, 122, 88, 42, 14, "SSM Parameter Store\nSecureString: web access code,\nthumbnail config, webhook token", C["sec"], size=7.8)
    path(ax, [(22, 113.6), (22, 103.4)], color="#444"); note(ax, 24, 110.5, "HTTPS", size=8, ha="left")
    path(ax, [(62, 113.6), (62, 109.5), (91, 109.5), (91, 103.4)], color="#444"); note(ax, 80, 111.2, "no stored keys", size=7.8, ha="center")
    box(ax, 8, 70, 156, 14, "KMS customer-managed key (rotation on): encrypts S3 uploads and thumbnails, both SQS queues, DynamoDB, SNS and CloudWatch Logs\nBucket policies: TLS only, public access blocked, uploads bucket accepts only presigned POSTs limited to 1 key, image types, 10 MB, 5 minutes", C["sec"], size=7.6, fill="#e9ecef", tcolor="#222", bold=False)
    box(ax, 8, 57, 156, 9, "Privacy by design: every output image is re-encoded without metadata, so GPS location, camera model and capture time never leave the worker", C["bad"], size=8.2, fill="#fff5f5", tcolor="#7a1010")
    zone(ax, 7, 6, 158, 47, "VPC 10.20.0.0/16: workers in private subnets, no public IPs, no NAT gateway", C["ok"], fill="#ebfbee")
    box(ax, 11, 10, 54, 34, "ECS task = container\n\nexecution role (used by the ECS agent):\npull the ECR image, write logs,\nread 2 SSM parameters, decrypt\n\ntask role (used by the code):\nreceive/delete THIS queue, read uploads/*,\nwrite thumbnails/*, put/get THIS table,\nuse THIS key", C["ecs"], size=7.6)
    box(ax, 72, 28, 44, 16, "Worker security group\nno inbound rules at all\noutbound 443 only: endpoints,\nS3 and DynamoDB prefix lists", C["net"], size=7.8)
    box(ax, 72, 10, 44, 14, "Container hardening\nnon-root user, read-only root\nfilesystem, writable /scratch\nvolume only, health check", C["net"], size=7.8)
    box(ax, 122, 28, 40, 16, "VPC endpoints\nS3 + DynamoDB (gateway)\nECR api/dkr, Logs, SQS, SSM\n(interface): traffic stays in AWS", C["ok"], size=7.8)
    box(ax, 122, 10, 40, 14, "Scans on every change\nCheckov (Terraform), Trivy\n(image), ECR scan on push,\nDependabot", C["gold"], size=7.8, fill="#fff9db", tcolor="#5c4400")
    arrow(ax, (65.6, 36), (71.4, 36)); arrow(ax, (116.6, 36), (121.4, 36))
    save(fig, "07-security-model.png")


def main():
    scaling()
    failures()
    cicd()
    security()
