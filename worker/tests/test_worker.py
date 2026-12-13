import json
import time

import boto3
import pytest
from moto import mock_aws

from app.config import Config
from app.main import Worker
from app.store import Store, image_id
from tests.test_processor import make_jpeg

REGION = "ap-southeast-1"
UPLOADS, THUMBS, TABLE = "px-uploads", "px-thumbs", "px-images"


@pytest.fixture
def env(tmp_path):
    with mock_aws():
        s3 = boto3.client("s3", region_name=REGION)
        loc = {"LocationConstraint": REGION}
        s3.create_bucket(Bucket=UPLOADS, CreateBucketConfiguration=loc)
        s3.create_bucket(Bucket=THUMBS, CreateBucketConfiguration=loc)
        sqs = boto3.client("sqs", region_name=REGION)
        queue_url = sqs.create_queue(QueueName="q")["QueueUrl"]
        ddb = boto3.resource("dynamodb", region_name=REGION)
        table = ddb.create_table(
            TableName=TABLE, BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "image_id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "image_id", "AttributeType": "S"}])
        cfg = Config(queue_url=queue_url, uploads_bucket=UPLOADS, thumbs_bucket=THUMBS,
                     table_name=TABLE, sizes=(150, 400), environment="test",
                     health_file=str(tmp_path / "hb"), wait_seconds=0)
        worker = Worker(cfg, sqs, Store(s3, table, THUMBS))
        yield worker, s3, sqs, table, cfg


def put_and_enqueue(s3, sqs, cfg, key, body):
    s3.put_object(Bucket=UPLOADS, Key=key, Body=body)
    etag = s3.head_object(Bucket=UPLOADS, Key=key)["ETag"].strip('"')
    event = {"Records": [{"eventName": "ObjectCreated:Put",
                          "s3": {"bucket": {"name": UPLOADS},
                                 "object": {"key": key.replace(" ", "+"), "eTag": etag}}}]}
    sqs.send_message(QueueUrl=cfg.queue_url, MessageBody=json.dumps(event))
    return etag


def queue_depth(sqs, cfg):
    attrs = sqs.get_queue_attributes(QueueUrl=cfg.queue_url, AttributeNames=["All"])["Attributes"]
    visible = int(attrs["ApproximateNumberOfMessages"])
    return visible + int(attrs["ApproximateNumberOfMessagesNotVisible"])


def test_happy_path_creates_thumbnails_item_and_deletes_message(env):
    worker, s3, sqs, table, cfg = env
    etag = put_and_enqueue(s3, sqs, cfg, "uploads/my photo.jpg", make_jpeg())
    assert worker.poll_once() == 1
    for size in cfg.sizes:
        s3.head_object(Bucket=THUMBS, Key=f"uploads/my photo/{size}.webp")
    item = table.get_item(Key={"image_id": image_id(UPLOADS, "uploads/my photo.jpg", etag)})["Item"]
    assert item["status"] == "DONE" and len(item["output_keys"]) == 2
    assert queue_depth(sqs, cfg) == 0


def test_duplicate_delivery_is_harmless(env):
    worker, s3, sqs, table, cfg = env
    put_and_enqueue(s3, sqs, cfg, "a.jpg", make_jpeg())
    first = sqs.receive_message(QueueUrl=cfg.queue_url)["Messages"][0]
    assert worker.handle(first) is True
    # same event delivered again (at-least-once)
    sqs.send_message(QueueUrl=cfg.queue_url, MessageBody=first["Body"])
    second = sqs.receive_message(QueueUrl=cfg.queue_url)["Messages"][0]
    assert worker.handle(second) is True
    assert table.scan()["Count"] == 1


def test_corrupt_image_is_left_on_queue_for_retry_and_dlq(env):
    worker, s3, sqs, table, cfg = env
    put_and_enqueue(s3, sqs, cfg, "bad.jpg", b"corrupt")
    message = sqs.receive_message(QueueUrl=cfg.queue_url)["Messages"][0]
    assert worker.handle(message) is False
    assert table.scan()["Count"] == 0
    assert queue_depth(sqs, cfg) == 1  # not deleted


def test_s3_test_event_is_deleted_and_ignored(env):
    worker, s3, sqs, table, cfg = env
    sqs.send_message(QueueUrl=cfg.queue_url, MessageBody=json.dumps({"Event": "s3:TestEvent"}))
    message = sqs.receive_message(QueueUrl=cfg.queue_url)["Messages"][0]
    assert worker.handle(message) is True
    assert queue_depth(sqs, cfg) == 0


def test_sigterm_releases_unprocessed_messages(env):
    worker, s3, sqs, table, cfg = env
    for name in ("1.jpg", "2.jpg", "3.jpg"):
        put_and_enqueue(s3, sqs, cfg, name, make_jpeg())
    worker.request_stop()
    assert worker.poll_once() == 3
    assert table.scan()["Count"] == 0  # nothing started after stop was requested
    time.sleep(0.1)
    attrs = sqs.get_queue_attributes(
        QueueUrl=cfg.queue_url, AttributeNames=["ApproximateNumberOfMessages"])["Attributes"]
    assert int(attrs["ApproximateNumberOfMessages"]) == 3  # handed back at once


def test_meta_json_describes_original_and_variants(env):
    from tests.test_processor import make_jpeg as jpeg_with_gps

    worker, s3, sqs, table, cfg = env
    put_and_enqueue(s3, sqs, cfg, "web/20260101000000-abcd1234/trip.jpg",
                    jpeg_with_gps(800, 400, gps=True))
    assert worker.poll_once() == 1
    meta = json.loads(s3.get_object(
        Bucket=THUMBS, Key="web/20260101000000-abcd1234/trip/meta.json")["Body"].read())
    assert meta["original"]["width"] == 800 and meta["original"]["format"] == "JPEG"
    assert [v["size"] for v in meta["variants"]] == [150, 400]
    assert meta["variants"][0]["width"] == 150 and meta["variants"][0]["bytes"] > 0
    assert meta["exif"]["gps"] is True and meta["exif"]["camera"] == "SecretCameraMaker Model X"
    assert meta["processing_ms"] >= 0 and meta["format"] == "webp"
    item = table.scan()["Items"][0]
    assert item["gps_found"] is True and item["variants"][0]["size"] == 150
