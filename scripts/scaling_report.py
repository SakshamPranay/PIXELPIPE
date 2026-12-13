"""Rebuild the scaling graph from CloudWatch metrics (works after the fact).

    python scripts/scaling_report.py --env dev --minutes 60

Queue depth comes from AWS/SQS, task counts from ECS Container Insights; both are recorded by
AWS whether or not a local sampler was running, so this is the authoritative record of a run.
Needs: pip install matplotlib
"""

import argparse
import csv
from datetime import UTC, datetime, timedelta
from pathlib import Path

from common import names


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", default="dev")
    parser.add_argument("--region", default=None)
    parser.add_argument("--minutes", type=int, default=60)
    parser.add_argument("--title", default="PixelPipe scaling under load")
    parser.add_argument("--out", default="docs/evidence")
    args = parser.parse_args()

    n = names(args.env, args.region)
    cw = n["session"].client("cloudwatch")
    end = datetime.now(UTC)
    start = end - timedelta(minutes=args.minutes)

    def sqs(metric: str) -> dict:
        return {"Namespace": "AWS/SQS", "MetricName": metric,
                "Dimensions": [{"Name": "QueueName", "Value": n["queue"]}]}

    def ecs(metric: str) -> dict:
        return {"Namespace": "ECS/ContainerInsights", "MetricName": metric,
                "Dimensions": [{"Name": "ClusterName", "Value": n["cluster"]},
                               {"Name": "ServiceName", "Value": n["service"]}]}

    series = {
        "visible": (sqs("ApproximateNumberOfMessagesVisible"), "Maximum"),
        "in_flight": (sqs("ApproximateNumberOfMessagesNotVisible"), "Maximum"),
        "running_tasks": (ecs("RunningTaskCount"), "Average"),
        "desired_tasks": (ecs("DesiredTaskCount"), "Average"),
    }
    queries = [{"Id": key, "MetricStat": {"Metric": metric, "Period": 60, "Stat": stat},
                "ReturnData": True} for key, (metric, stat) in series.items()]
    data: dict[str, dict] = {k: {} for k in series}
    token = None
    while True:
        kwargs = {"MetricDataQueries": queries, "StartTime": start, "EndTime": end,
                  "ScanBy": "TimestampAscending"}
        if token:
            kwargs["NextToken"] = token
        result = cw.get_metric_data(**kwargs)
        for item in result["MetricDataResults"]:
            for ts, value in zip(item["Timestamps"], item["Values"], strict=True):
                data[item["Id"]][ts] = value
        token = result.get("NextToken")
        if not token:
            break

    stamps = sorted(set().union(*[set(v) for v in data.values()]))
    if not stamps:
        raise SystemExit("no metric data in that window")
    rows = [{"time_utc": t.strftime("%H:%M"), **{k: data[k].get(t, 0) for k in series}}
            for t in stamps]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "scaling-report.csv", "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    minutes = [(t - stamps[0]).total_seconds() / 60 for t in stamps]
    fig, ax1 = plt.subplots(figsize=(11, 5))
    ax1.plot(minutes, [r["visible"] for r in rows], color="tab:blue", label="Messages visible")
    ax1.plot(minutes, [r["in_flight"] for r in rows], color="tab:cyan", label="In flight")
    ax1.set_xlabel(f"Minutes (start {stamps[0].strftime('%H:%M')} UTC)")
    ax1.set_ylabel("Queue messages")
    ax2 = ax1.twinx()
    ax2.step(minutes, [r["running_tasks"] for r in rows], where="post", color="tab:red",
             label="Running tasks")
    ax2.step(minutes, [r["desired_tasks"] for r in rows], where="post", color="tab:orange",
             linestyle="--", label="Desired tasks")
    ax2.set_ylabel("ECS tasks")
    lines = ax1.get_lines() + ax2.get_lines()
    ax1.legend(lines, [line.get_label() for line in lines], loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=4)
    plt.title(f"{args.title} ({args.env})")
    fig.tight_layout()
    fig.savefig(out / "scaling-report.png", dpi=150)
    print(f"wrote {out / 'scaling-report.png'} and scaling-report.csv ({len(rows)} points)")


if __name__ == "__main__":
    main()
