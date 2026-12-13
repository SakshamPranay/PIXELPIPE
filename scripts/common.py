"""Shared helpers: resolve resource names by the project's naming convention."""

import boto3

PROJECT = "pixelpipe"


def names(environment: str, region: str | None = None) -> dict:
    session = boto3.session.Session(region_name=region)
    account = session.client("sts").get_caller_identity()["Account"]
    base = f"{PROJECT}-{environment}"
    return {
        "session": session,
        "account": account,
        "cluster": base,
        "service": f"{base}-worker",
        "queue": f"{base}-jobs",
        "dlq": f"{base}-jobs-dlq",
        "table": f"{base}-images",
        "uploads": f"{PROJECT}-uploads-{environment}-{account}",
        "thumbs": f"{PROJECT}-thumbs-{environment}-{account}",
    }


def sample_jpeg(width: int = 3000, height: int = 2000, seed: int = 0) -> bytes:
    """A noisy photo-like JPEG so resizing does real work."""
    import io
    import random

    from PIL import Image

    rng = random.Random(seed)
    image = Image.effect_noise((width, height), 64).convert("RGB")
    tint = Image.new("RGB", (width, height), (rng.randrange(256), rng.randrange(256), rng.randrange(256)))
    image = Image.blend(image, tint, 0.4)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()
