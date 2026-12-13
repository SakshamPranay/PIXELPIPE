"""S3 and DynamoDB access, including the idempotent (exactly-once-effect) write."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from botocore.exceptions import ClientError

from .processor import ProcessedImage


def image_id(bucket: str, key: str, etag: str) -> str:
    return f"{bucket}/{key}#{etag.strip(chr(34))}"


def build_meta(*, bucket: str, key: str, source_bytes: int, processed: ProcessedImage,
               processing_ms: int, worker_id: str) -> dict:
    """Everything the web page needs to show original vs thumbnails (stored next to the outputs)."""
    src = processed.source
    return {
        "version": 1,
        "source_bucket": bucket,
        "source_key": key,
        "original": {"width": processed.width, "height": processed.height,
                     "bytes": source_bytes, "format": src.format},
        "format": "webp",
        "variants": [{"size": v.size, "width": v.width, "height": v.height, "bytes": v.nbytes,
                      "key": output_key(key, v.size)} for v in processed.variants],
        "exif": {"found": src.found, "gps": src.gps, "camera": src.camera, "taken": src.taken},
        "processing_ms": processing_ms,
        "worker": worker_id,
        "processed_at": datetime.now(UTC).isoformat(),
    }


def output_key(source_key: str, size: int) -> str:
    stem = source_key.rsplit(".", 1)[0]
    return f"{stem}/{size}.webp"


class Store:
    def __init__(self, s3_client, table, thumbs_bucket: str):
        self.s3 = s3_client
        self.table = table
        self.thumbs_bucket = thumbs_bucket

    def download(self, bucket: str, key: str) -> tuple[bytes, str]:
        response = self.s3.get_object(Bucket=bucket, Key=key)
        return response["Body"].read(), response["ETag"]

    def is_done(self, item_id: str) -> bool:
        item = self.table.get_item(Key={"image_id": item_id}, ConsistentRead=True).get("Item")
        return bool(item) and item.get("status") == "DONE"

    def upload_meta(self, source_key: str, meta: dict) -> None:
        stem = source_key.rsplit(".", 1)[0]
        self.s3.put_object(Bucket=self.thumbs_bucket, Key=f"{stem}/meta.json",
                           Body=json.dumps(meta).encode(), ContentType="application/json")

    def upload_variants(self, source_key: str, processed: ProcessedImage) -> list[str]:
        keys = []
        for variant in processed.variants:
            key = output_key(source_key, variant.size)
            self.s3.put_object(Bucket=self.thumbs_bucket, Key=key, Body=variant.data,
                               ContentType="image/webp")
            keys.append(key)
        return keys

    def record(self, *, item_id: str, bucket: str, key: str, etag: str, source_bytes: int,
               processed: ProcessedImage, output_keys: list[str], duration_ms: int,
               worker_id: str) -> bool:
        """Conditional PutItem. Returns False if another worker already recorded this image."""
        try:
            self.table.put_item(
                Item={
                    "image_id": item_id,
                    "source_bucket": bucket,
                    "source_key": key,
                    "etag": etag.strip('"'),
                    "status": "DONE",
                    "sizes": [v.size for v in processed.variants],
                    "output_keys": output_keys,
                    "width": processed.width,
                    "height": processed.height,
                    "bytes": source_bytes,
                    "original_format": processed.source.format,
                    "exif_found": processed.source.found,
                    "gps_found": processed.source.gps,
                    "variants": [{"size": v.size, "width": v.width, "height": v.height,
                                  "bytes": v.nbytes} for v in processed.variants],
                    "processed_at": datetime.now(UTC).isoformat(),
                    "worker_task_id": worker_id,
                    "duration_ms": duration_ms,
                },
                ConditionExpression="attribute_not_exists(image_id)",
            )
            return True
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise
