"""Regenerate docs/architecture.png:  python docs/build_architecture.py  (needs matplotlib)."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

fig, ax = plt.subplots(figsize=(17, 9.6))
ax.set_xlim(0, 170)
ax.set_ylim(0, 96)
ax.axis("off")

C = {"s3": "#3f8624", "sqs": "#d6336c", "ecs": "#e8590c", "ddb": "#2f6fb0", "mon": "#b5457a",
     "sec": "#5b5b5b", "ci": "#343a40", "dlq": "#a61e4d"}


def box(x, y, w, h, text, color, size=9.5, fill=None, dashed=False, tcolor="white", bold=True):
    patch = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.25,rounding_size=1.2",
                           linewidth=1.6, edgecolor=color, facecolor=fill or color,
                           linestyle="--" if dashed else "-")
    ax.add_patch(patch)
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=size,
            color=tcolor, fontweight="bold" if bold else "normal", linespacing=1.25)


def region(x, y, w, h, label, color, fill, dashed=False):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.2,rounding_size=1.5",
                                linewidth=1.8, edgecolor=color, facecolor=fill,
                                linestyle="--" if dashed else "-"))
    ax.text(x + 1.2, y + h - 1.6, label, fontsize=9.5, color=color, fontweight="bold", va="top")


def arrow(p, q, color="#222", style="-|>", dashed=False, rad=0.0, lw=2.0):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=16, linewidth=lw,
                                 color=color, linestyle="--" if dashed else "-",
                                 connectionstyle=f"arc3,rad={rad}", zorder=5))


def num(x, y, n):
    ax.add_patch(plt.Circle((x, y), 1.9, color="#111", zorder=9))
    ax.text(x, y, str(n), ha="center", va="center", color="white", fontsize=11,
            fontweight="bold", zorder=10)


ax.text(2, 93.5, "PixelPipe: event-driven image processing on AWS (ap-southeast-1)", fontsize=16,
        fontweight="bold")
ax.text(2, 90.2, "S3 -> SQS (+DLQ) -> ECS Fargate workers -> S3 thumbnails + DynamoDB, scaled on queue depth",
        fontsize=10.5, color="#444")

region(1, 3, 168, 84, "AWS Region ap-southeast-1", "#232f3e", "#fbfbfd")

# --- left: ingest
box(3.5, 44, 11, 9, "Browser\n(web UI)", C["ci"])
box(3.5, 60, 36, 10, "API Gateway + Lambda  (HTTPS)\nserves the page, signs uploads,\nlists images, live status, burst", C["ecs"], size=8.3, fill="#c2410c")
arrow((9, 53.6), (9, 59.4))
arrow((30, 59.4), (30, 53.6), C["ecs"], dashed=True)
ax.text(31, 56.2, "presigned POST", fontsize=8, color=C["ecs"])
ax.text(10, 56.2, "page + API", fontsize=8, color="#222")
box(19, 44, 20, 9, "S3 uploads bucket\nSSE-KMS, TLS-only", C["s3"], size=8.5)
box(45, 44, 19, 9, "SQS jobs queue\nlong polling 20 s,\nbatches of 10", C["sqs"], size=8.5)
box(45, 28, 19, 8, "Dead-letter queue\nmaxReceiveCount = 3", C["dlq"], size=8.5)
box(45, 17, 19, 7, "SNS topic -> email", C["mon"], size=8.5)
arrow((14.9, 48.5), (18.4, 48.5))
num(16.7, 51.6, 1)
ax.text(3.5, 71.2, "web front end", fontsize=8.5, color="#c2410c", fontweight="bold")
arrow((39.4, 48.5), (44.4, 48.5))
num(41.9, 51.6, 2)
arrow((54.5, 43.6), (54.5, 36.6), C["dlq"], dashed=True)
ax.text(55.4, 39.6, "after 3 failures", fontsize=8, color=C["dlq"])
arrow((54.5, 27.6), (54.5, 24.6), C["mon"], dashed=True)
ax.text(55.4, 25.7, "alarm", fontsize=8, color=C["mon"])

# --- VPC
region(68, 8, 70, 70, "VPC 10.20.0.0/16  (private subnets, no NAT)", "#2b8a3e", "#f4fbf4")
region(71, 32, 31, 36, "AZ a  -  private subnet", "#2b8a3e", "#ecf7ec", dashed=True)
region(104, 32, 31, 36, "AZ b  -  private subnet", "#2b8a3e", "#ecf7ec", dashed=True)
for x in (74, 107):
    box(x, 53, 25, 8, "ECS Fargate worker\n0.5 vCPU / 1 GB, non-root", C["ecs"], size=8.3)
    box(x, 41, 25, 8, "More workers on Spot\n(1 on-demand base)", C["ecs"], size=8.3, fill="#f59f66")
ax.text(86.5, 35.2, "scales 0 to 10 tasks", fontsize=8.5, ha="center", color="#a04000")
ax.text(119.5, 35.2, "SG: no inbound, 443 out only", fontsize=8.5, ha="center", color="#a04000")

box(71, 12, 64, 8.5, "VPC endpoints: S3 + DynamoDB (gateway, free)\nECR api + dkr, CloudWatch Logs, SQS, SSM (interface)", "#2b8a3e", size=8.5, fill="#c9e8cb", tcolor="#1b5e20")
box(71, 22.5, 64, 6.5, "Worker SG egress: endpoints SG + S3 / DynamoDB prefix lists, port 443", "#2b8a3e", size=8, fill="#ffffff", tcolor="#1b5e20", bold=False)

arrow((64.6, 48.5), (73.5, 57), rad=-0.15)
num(68.6, 54.5, 3)

# --- right side
box(143, 63, 25, 9, "S3 thumbnails bucket\n3 WebP sizes, no EXIF\nSSE-KMS", C["s3"], size=8)
box(143, 49, 25, 9, "DynamoDB table\nconditional PutItem\non-demand + PITR", C["ddb"], size=8)
box(143, 34, 25, 9, "CloudWatch Logs,\nEMF metrics, dashboard", C["mon"], size=8)
arrow((132.5, 58), (142.6, 67.5), rad=0.1)
num(138.6, 65.6, 4)
arrow((132.5, 56), (142.6, 53.5))
num(138.2, 56.2, 5)
arrow((132.5, 45), (142.6, 38.5), C["mon"], rad=-0.1)

# --- scaling control loop
box(76, 80, 58, 5.2, "CloudWatch alarm: ApproximateNumberOfMessagesVisible\n-> Application Auto Scaling (step scaling, exact capacity)", C["mon"], size=8)
arrow((52, 53.6), (75.6, 82.6), C["mon"], rad=-0.25, dashed=True)
ax.text(44, 75.5, "queue depth metric", fontsize=8, color=C["mon"])
arrow((110, 79.6), (110, 68.4), C["mon"])
num(114, 71.2, 6)

# --- bottom: CI/CD + security
box(4, 8.5, 17, 7.5, "GitHub Actions\nOIDC, no keys", C["ci"], size=8.5)
box(25, 8.5, 17, 7.5, "ECR\nimmutable tags,\nscan on push", C["ecs"], size=8.5)
arrow((21.4, 12.2), (24.6, 12.2))
arrow((42.4, 11.5), (70.6, 14.5), C["ecs"], dashed=True)
ax.text(44, 7.6, "image pull via ECR endpoints", fontsize=8, color=C["ecs"])
ax.text(4, 5.2, "CI/CD: lint + tests + Trivy -> push (tag = git SHA) -> rolling deploy + circuit-breaker rollback + smoke-test gate",
        fontsize=8.3, color="#222")

box(4, 22, 36, 14, "AWS KMS customer-managed key\nencrypts S3, SQS, DynamoDB,\nSNS and CloudWatch Logs\nIAM: separate task / execution roles,\nexact ARNs (few unavoidable exceptions)", C["sec"], size=8, fill="#e9ecef", tcolor="#222")
ax.text(4, 38.2, "Security", fontsize=9.5, fontweight="bold", color=C["sec"])

plt.savefig("docs/architecture.png", dpi=170, bbox_inches="tight", facecolor="white")
print("wrote docs/architecture.png")
