"""Container health check: `python -m app.health` exits 0 while the poll loop is alive.

The poll loop touches the heartbeat file on every iteration; a hung worker stops
touching it, the check fails, and ECS replaces the task (auto-healing).
"""

from __future__ import annotations

import os
import sys
import time

MAX_AGE_SECONDS = int(os.environ.get("HEALTH_MAX_AGE", "180"))


def is_healthy(path: str, max_age: int = MAX_AGE_SECONDS, now: float | None = None) -> bool:
    try:
        age = (now or time.time()) - os.stat(path).st_mtime
    except OSError:
        return False
    return age <= max_age


if __name__ == "__main__":
    sys.exit(0 if is_healthy(os.environ.get("HEALTH_FILE", "/scratch/heartbeat")) else 1)
