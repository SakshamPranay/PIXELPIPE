"""Structured JSON logs and CloudWatch Embedded Metric Format (EMF) metrics.

Both are written to stdout; the ECS awslogs driver ships them to CloudWatch Logs,
which turns EMF lines into custom metrics (namespace PixelPipe) automatically.
"""

from __future__ import annotations

import json
import sys
import time

NAMESPACE = "PixelPipe"


def log(level: str, message: str, **fields) -> None:
    record = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "level": level,
              "message": message, **fields}
    print(json.dumps(record, default=str), file=sys.stdout, flush=True)


def emit_metrics(environment: str, metrics: dict[str, tuple[float, str]]) -> None:
    """metrics: {"ImagesProcessed": (1, "Count"), "ProcessingLatencyMs": (123, "Milliseconds")}"""
    body = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [
                {
                    "Namespace": NAMESPACE,
                    "Dimensions": [["Environment"]],
                    "Metrics": [{"Name": n, "Unit": unit} for n, (_, unit) in metrics.items()],
                }
            ],
        },
        "Environment": environment,
        **{n: value for n, (value, _) in metrics.items()},
    }
    print(json.dumps(body), file=sys.stdout, flush=True)
