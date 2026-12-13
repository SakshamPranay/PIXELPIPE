"""Runtime configuration, read once from environment variables.

In ECS the values come from the task definition: plain values as `environment`,
SSM Parameter Store values (including the SecureString token) as `secrets`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    queue_url: str
    uploads_bucket: str
    thumbs_bucket: str
    table_name: str
    sizes: tuple[int, ...]
    environment: str
    health_file: str = "/scratch/heartbeat"
    wait_seconds: int = 20
    batch_size: int = 10
    max_image_pixels: int = 100_000_000
    webhook_url: str = ""
    webhook_token: str = ""


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable {name}")
    return value


def parse_sizes(raw: str) -> tuple[int, ...]:
    sizes = tuple(int(part) for part in raw.split(",") if part.strip())
    if not sizes or any(s <= 0 for s in sizes):
        raise ValueError(f"Invalid SIZES value: {raw!r}")
    return sizes


def load() -> Config:
    return Config(
        queue_url=_required("QUEUE_URL"),
        uploads_bucket=_required("UPLOADS_BUCKET"),
        thumbs_bucket=_required("THUMBS_BUCKET"),
        table_name=_required("TABLE_NAME"),
        sizes=parse_sizes(os.environ.get("SIZES", "150,400,800")),
        environment=os.environ.get("ENVIRONMENT", "dev"),
        health_file=os.environ.get("HEALTH_FILE", "/scratch/heartbeat"),
        wait_seconds=int(os.environ.get("WAIT_SECONDS", "20")),
        batch_size=int(os.environ.get("BATCH_SIZE", "10")),
        webhook_url=os.environ.get("WEBHOOK_URL", ""),
        webhook_token=os.environ.get("WEBHOOK_TOKEN", ""),
    )
