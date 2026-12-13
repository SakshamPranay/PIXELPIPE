import os
import time

import pytest

from app.config import parse_sizes
from app.health import is_healthy


def test_health_fresh_and_stale(tmp_path):
    path = tmp_path / "hb"
    assert not is_healthy(str(path))  # missing file
    path.write_text("x")
    assert is_healthy(str(path), max_age=60)
    old = time.time() - 600
    os.utime(path, (old, old))
    assert not is_healthy(str(path), max_age=60)


def test_parse_sizes():
    assert parse_sizes("150, 400,800") == (150, 400, 800)
    with pytest.raises(ValueError):
        parse_sizes("0,10")
