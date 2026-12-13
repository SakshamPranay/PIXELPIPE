"""Queue consumer: long-poll SQS, process each S3 event record, delete on success.

Guarantees
- At-least-once delivery is tolerated: work is idempotent (DynamoDB conditional write).
- A message is deleted only after thumbnails are stored and metadata is recorded.
- Failures are left on the queue; after maxReceiveCount they move to the DLQ.
- SIGTERM (Spot interruption / deployment / scale-in): finish the current image, hand
  unprocessed messages back immediately, stop polling.
"""

from __future__ import annotations

import json
import os
import signal
import socket
import sys
import time
import urllib.request
from urllib.parse import unquote_plus

import boto3

from . import config as config_module
from .config import Config
from .logs import emit_metrics, log
from .processor import build_variants
from .store import Store, build_meta, image_id


def _worker_id() -> str:
    arn_hint = os.environ.get("ECS_CONTAINER_METADATA_URI_V4", "")
    return arn_hint.rsplit("/", 1)[-1] or socket.gethostname()


class Worker:
    def __init__(self, cfg: Config, sqs, store: Store):
        self.cfg = cfg
        self.sqs = sqs
        self.store = store
        self.stopping = False
        self.worker_id = _worker_id()

    # -- lifecycle ---------------------------------------------------------
    def request_stop(self, *_args) -> None:
        log("INFO", "SIGTERM received, finishing current image", worker=self.worker_id)
        self.stopping = True

    def heartbeat(self) -> None:
        try:
            with open(self.cfg.health_file, "w") as handle:
                handle.write(str(time.time()))
        except OSError:
            pass

    def run(self) -> None:
        log("INFO", "worker started", worker=self.worker_id, sizes=self.cfg.sizes)
        while not self.stopping:
            self.heartbeat()
            self.poll_once()
        log("INFO", "worker stopped cleanly", worker=self.worker_id)

    def poll_once(self) -> int:
        response = self.sqs.receive_message(
            QueueUrl=self.cfg.queue_url,
            MaxNumberOfMessages=self.cfg.batch_size,
            WaitTimeSeconds=self.cfg.wait_seconds,
        )
        messages = response.get("Messages", [])
        for index, message in enumerate(messages):
            if self.stopping:
                self.release(messages[index:])
                break
            self.handle(message)
        return len(messages)

    def release(self, messages) -> None:
        for message in messages:
            self.sqs.change_message_visibility(
                QueueUrl=self.cfg.queue_url, ReceiptHandle=message["ReceiptHandle"],
                VisibilityTimeout=0)

    # -- message handling --------------------------------------------------
    def handle(self, message: dict) -> bool:
        """Returns True if the message was deleted (success or ignorable)."""
        self.heartbeat()
        started = time.monotonic()
        try:
            body = json.loads(message["Body"])
            processed_count = 0
            for record in body.get("Records", []):
                if self.process_record(record):
                    processed_count += 1
        except Exception as exc:  # noqa: BLE001 - leave message for retry / DLQ
            log("ERROR", "processing failed", error=str(exc), error_type=type(exc).__name__,
                message_id=message.get("MessageId"))
            emit_metrics(self.cfg.environment, {"ProcessingErrors": (1, "Count")})
            return False

        self.sqs.delete_message(QueueUrl=self.cfg.queue_url, ReceiptHandle=message["ReceiptHandle"])
        if processed_count:
            elapsed_ms = (time.monotonic() - started) * 1000
            emit_metrics(self.cfg.environment, {
                "ImagesProcessed": (processed_count, "Count"),
                "ProcessingLatencyMs": (elapsed_ms / processed_count, "Milliseconds"),
            })
        return True

    def process_record(self, record: dict) -> bool:
        """Returns True if an image was processed (False for skipped/duplicate records)."""
        if not record.get("eventName", "").startswith("ObjectCreated"):
            return False
        s3_info = record["s3"]
        bucket = s3_info["bucket"]["name"]
        key = unquote_plus(s3_info["object"]["key"])
        if bucket != self.cfg.uploads_bucket:
            log("WARN", "ignoring event from unexpected bucket", bucket=bucket)
            return False

        data, etag = self.store.download(bucket, key)
        item_id = image_id(bucket, key, s3_info["object"].get("eTag") or etag)
        if self.store.is_done(item_id):
            log("INFO", "already processed, skipping", image_id=item_id)
            return False

        started = time.monotonic()
        processed = build_variants(data, self.cfg.sizes, self.cfg.max_image_pixels)
        processing_ms = int((time.monotonic() - started) * 1000)
        meta = build_meta(bucket=bucket, key=key, source_bytes=len(data), processed=processed,
                          processing_ms=processing_ms, worker_id=self.worker_id)
        self.store.upload_meta(key, meta)  # before the variants: listed once sizes exist
        output_keys = self.store.upload_variants(key, processed)
        duration_ms = int((time.monotonic() - started) * 1000)
        created = self.store.record(
            item_id=item_id, bucket=bucket, key=key, etag=etag, source_bytes=len(data),
            processed=processed, output_keys=output_keys, duration_ms=duration_ms,
            worker_id=self.worker_id)
        log("INFO", "image processed" if created else "duplicate write ignored",
            image_id=item_id, duration_ms=duration_ms, outputs=len(output_keys))
        if created:
            self.notify(item_id, output_keys)
        return created

    def notify(self, item_id: str, output_keys: list[str]) -> None:
        if not self.cfg.webhook_url:
            return
        payload = json.dumps({"image_id": item_id, "outputs": output_keys}).encode()
        request = urllib.request.Request(
            self.cfg.webhook_url, data=payload, method="POST",
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self.cfg.webhook_token}"})
        try:
            urllib.request.urlopen(request, timeout=5)  # noqa: S310 - operator-configured URL
        except Exception as exc:  # noqa: BLE001 - notification is best effort
            log("WARN", "webhook failed", error=str(exc))


def main() -> int:
    if os.environ.get("BROKEN", "").lower() == "true":
        # Used to demonstrate the ECS deployment circuit breaker / rollback.
        log("ERROR", "BROKEN=true: simulating a bad release, exiting")
        return 1
    cfg = config_module.load()
    store = Store(boto3.client("s3"), boto3.resource("dynamodb").Table(cfg.table_name),
                  cfg.thumbs_bucket)
    worker = Worker(cfg, boto3.client("sqs"), store)
    signal.signal(signal.SIGTERM, worker.request_stop)
    signal.signal(signal.SIGINT, worker.request_stop)
    worker.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
