"""Burst load test that produces the scaling evidence (scaling-report.png + CSV).

    python scripts/loadtest.py --env dev --count 1000

Uploads a few seed images, then fires COUNT server-side copies (each copy fires an
S3 event just like a real upload, without needing upload bandwidth). Polls queue depth,
running tasks and desired count every 15 s until the queue drains and tasks scale back in.
Needs: pip install matplotlib
"""

import argparse
import csv
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from botocore.exceptions import BotoCoreError, ClientError
from common import names, sample_jpeg


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", default="dev")
    parser.add_argument("--region", default=None)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--out", default="docs/evidence")
    parser.add_argument("--max-minutes", type=int, default=30)
    args = parser.parse_args()

    n = names(args.env, args.region)
    s3 = n["session"].client("s3")
    sqs = n["session"].client("sqs")
    ecs = n["session"].client("ecs")
    queue_url = sqs.get_queue_url(QueueName=n["queue"])["QueueUrl"]
    run = uuid.uuid4().hex[:8]

    seeds = []
    for i in range(5):
        key = f"loadtest/{run}/seed-{i}.jpg"
        s3.put_object(Bucket=n["uploads"], Key=key, Body=sample_jpeg(4000, 3000, seed=i))
        seeds.append(key)
    time.sleep(2)  # seed uploads also generate events; fine, they are real images

    def copy(i: int) -> None:
        s3.copy_object(Bucket=n["uploads"], Key=f"loadtest/{run}/img-{i:05d}.jpg",
                       CopySource={"Bucket": n["uploads"], "Key": seeds[i % len(seeds)]})

    start = time.time()
    with ThreadPoolExecutor(max_workers=32) as pool:
        list(pool.map(copy, range(args.count)))
    print(f"burst of {args.count} images sent in {time.time() - start:.1f}s; sampling ...")

    rows = []
    t0 = time.time()
    drained_at = None
    while time.time() - t0 < args.max_minutes * 60:
        try:
            attrs = sqs.get_queue_attributes(QueueUrl=queue_url, AttributeNames=["All"])["Attributes"]
            svc = ecs.describe_services(cluster=n["cluster"], services=[n["service"]])["services"][0]
        except (BotoCoreError, ClientError) as exc:  # transient network/TLS blips must not end a long run
            print(f"sample failed ({type(exc).__name__}); retrying")
            time.sleep(15)
            continue
        row = {
            "elapsed_s": int(time.time() - t0),
            "visible": int(attrs["ApproximateNumberOfMessages"]),
            "in_flight": int(attrs["ApproximateNumberOfMessagesNotVisible"]),
            "running_tasks": svc["runningCount"],
            "desired_tasks": svc["desiredCount"],
        }
        rows.append(row)
        print(row)
        if row["visible"] + row["in_flight"] == 0 and drained_at is None:
            drained_at = row["elapsed_s"]
        settled = row["running_tasks"] == row["desired_tasks"]
        if drained_at is not None and settled and row["elapsed_s"] > drained_at + 420:
            break  # queue drained and workers scaled back in
        time.sleep(15)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "scaling-report.csv", "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    minutes = [r["elapsed_s"] / 60 for r in rows]
    fig, ax1 = plt.subplots(figsize=(10, 5))
    ax1.plot(minutes, [r["visible"] for r in rows], color="tab:blue", label="Messages visible")
    ax1.plot(minutes, [r["in_flight"] for r in rows], color="tab:cyan", label="In flight")
    ax1.set_xlabel("Minutes since burst")
    ax1.set_ylabel("Queue messages")
    ax2 = ax1.twinx()
    ax2.step(minutes, [r["running_tasks"] for r in rows], where="post", color="tab:red",
             label="Running tasks")
    ax2.set_ylabel("ECS tasks")
    lines = ax1.get_lines() + ax2.get_lines()
    ax1.legend(lines, [line.get_label() for line in lines], loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=4)
    drain = f"drained after {drained_at / 60:.1f} min" if drained_at is not None else "not drained"
    plt.title(f"PixelPipe scaling: {args.count} images, {args.env} ({drain})")
    fig.tight_layout()
    fig.savefig(out / "scaling-report.png", dpi=150)
    print(f"wrote {out / 'scaling-report.png'}")


if __name__ == "__main__":
    main()
