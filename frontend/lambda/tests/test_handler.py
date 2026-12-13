import json
import os
import sys

import boto3
import pytest
from moto import mock_aws

os.environ.update({
    "AWS_ACCESS_KEY_ID": "t", "AWS_SECRET_ACCESS_KEY": "t", "AWS_DEFAULT_REGION": "ap-southeast-1",
    "AWS_REGION": "ap-southeast-1", "UPLOADS_BUCKET": "pp-up", "THUMBS_BUCKET": "pp-th",
    "CLUSTER_NAME": "c", "SERVICE_NAME": "s", "CODE_PARAMETER": "/pp/code",
    "SITE_DIR": os.path.join(os.path.dirname(__file__), "..", "..", "site")})
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import handler

REGION = "ap-southeast-1"


@pytest.fixture
def aws():
    with mock_aws():
        loc = {"LocationConstraint": REGION}
        s3 = boto3.client("s3", region_name=REGION)
        s3.create_bucket(Bucket="pp-up", CreateBucketConfiguration=loc)
        s3.create_bucket(Bucket="pp-th", CreateBucketConfiguration=loc)
        s3.put_object(Bucket="pp-up", Key="seed/sample.jpg", Body=b"seed")
        sqs = boto3.client("sqs", region_name=REGION)
        handler.QUEUE_URL = sqs.create_queue(QueueName="q")["QueueUrl"]
        handler.DLQ_URL = sqs.create_queue(QueueName="dlq")["QueueUrl"]
        boto3.client("ssm", region_name=REGION).put_parameter(
            Name="/pp/code", Value="letmein", Type="SecureString")
        handler._code_cache.clear()
        handler.s3 = boto3.client("s3", region_name=REGION)
        handler.sqs, handler.ssm = sqs, boto3.client("ssm", region_name=REGION)
        yield s3


def call(method, path, body=None, code="letmein"):
    event = {"requestContext": {"http": {"method": method}}, "rawPath": path,
             "headers": {"x-demo-code": code} if code is not None else {},
             "body": json.dumps(body) if body is not None else None}
    resp = handler.handler(event)
    return resp["statusCode"], json.loads(resp["body"])


def test_requires_access_code(aws):
    assert call("GET", "/api/images", code="wrong")[0] == 401
    assert call("GET", "/api/images", code=None)[0] == 401
    assert call("GET", "/api/nope")[0] == 404


def test_upload_url_signs_a_constrained_post(aws):
    status, body = call("POST", "/api/upload-url", {"filename": "My Photo!.JPG", "size": 1000})
    assert status == 200
    assert body["key"].startswith("web/") and body["key"].endswith("/My_Photo_.jpg")
    assert body["fields"]["Content-Type"] == "image/jpeg"
    policy = json.loads(__import__("base64").b64decode(body["fields"]["policy"]))
    assert ["content-length-range", 1, 10 * 1024 * 1024] in policy["conditions"]


@pytest.mark.parametrize("payload", [
    {"filename": "virus.exe"}, {"filename": ""}, {"filename": "a.jpg", "size": 11 * 1024 * 1024},
    {"filename": "a.jpg", "contentType": "text/html"}])
def test_upload_url_rejects_bad_requests(aws, payload):
    assert call("POST", "/api/upload-url", payload)[0] == 400


def test_images_lists_newest_complete_sets(aws):
    for folder, stem in (("20260101000000-aaaaaaaa", "old"), ("20260102000000-bbbbbbbb", "new")):
        for size in ("150", "400", "800"):
            aws.put_object(Bucket="pp-th", Key=f"web/{folder}/{stem}/{size}.webp", Body=b"x")
    # incomplete set (no 800 px): must not be listed
    aws.put_object(Bucket="pp-th", Key="web/20260103000000-cccccccc/half/400.webp", Body=b"x")
    aws.put_object(Bucket="pp-th", Key="burst/x/img/400.webp", Body=b"x")  # never shown
    status, body = call("GET", "/api/images")
    assert status == 200
    assert {i["name"] for i in body["images"]} == {"old", "new"}
    assert all(i["thumb"].startswith("https://") for i in body["images"])
    assert all("pp-th" in i["thumb"] for i in body["images"])


def test_burst_copies_seed_and_enforces_limit(aws):
    status, body = call("POST", "/api/burst", {"count": 7})
    assert (status, body["sent"]) == (200, 7)
    keys = aws.list_objects_v2(Bucket="pp-up", Prefix="burst/")["KeyCount"]
    assert keys == 7
    assert call("POST", "/api/burst", {"count": 1001})[0] == 400
    assert call("POST", "/api/burst", {"count": "abc"})[0] == 400


def test_status_reports_queue_and_workers(aws, monkeypatch):
    class FakeEcs:
        def describe_services(self, **_):
            return {"services": [{"runningCount": 3, "desiredCount": 5, "pendingCount": 2}]}

    monkeypatch.setattr(handler, "ecs", FakeEcs())
    sqs = boto3.client("sqs", region_name=REGION)
    sqs.send_message(QueueUrl=handler.QUEUE_URL, MessageBody="x")
    status, body = call("GET", "/api/status")
    assert status == 200
    assert body["workers"] == {"running": 3, "desired": 5, "pending": 2}
    assert body["queue"]["waiting"] == 1 and body["queue"]["failed"] == 0


def test_serves_the_page_without_a_code(aws):
    for path, ctype in (("/", "text/html"), ("/app.js", "javascript"), ("/styles.css", "text/css")):
        event = {"requestContext": {"http": {"method": "GET"}}, "rawPath": path, "headers": {}}
        resp = handler.handler(event)
        assert resp["statusCode"] == 200 and ctype in resp["headers"]["content-type"]
        assert "frame-ancestors 'none'" in resp["headers"]["content-security-policy"]
    missing = {"requestContext": {"http": {"method": "GET"}}, "rawPath": "/../handler.py",
               "headers": {}}
    assert handler.handler(missing)["statusCode"] == 404


def _put_processed(s3, folder="20260102000000-bbbbbbbb", stem="trip", with_meta=True):
    base = f"web/{folder}/{stem}"
    dims = {"150": (150, 113, 3000), "400": (400, 300, 14000), "800": (800, 600, 52000)}
    for size in dims:
        s3.put_object(Bucket="pp-th", Key=f"{base}/{size}.webp", Body=b"x" * 10)
    if with_meta:
        meta = {"version": 1, "source_bucket": "pp-up", "source_key": f"web/{folder}/{stem}.jpg",
                "original": {"width": 4000, "height": 3000, "bytes": 2_900_000, "format": "JPEG"},
                "format": "webp",
                "variants": [{"size": int(s), "width": w, "height": h, "bytes": b,
                              "key": f"{base}/{s}.webp"} for s, (w, h, b) in dims.items()],
                "exif": {"found": True, "gps": True, "camera": "Apple iPhone 15 Pro",
                         "taken": "2026:12:13 18:41:07"},
                "processing_ms": 412, "worker": "3f2a9c1d77aa",
                "processed_at": "2026-01-02T00:00:06+00:00"}
        s3.put_object(Bucket="pp-th", Key=f"{base}/meta.json", Body=json.dumps(meta))


def test_images_include_original_vs_variants_comparison(aws):
    _put_processed(aws)
    status, body = call("GET", "/api/images")
    assert status == 200
    item = body["images"][0]
    assert item["original"]["width"] == 4000 and item["original"]["bytes"] == 2_900_000
    assert item["original"]["url"].startswith("https://") and "pp-up" in item["original"]["url"]
    assert [v["size"] for v in item["variants"]] == [150, 400, 800]
    v400 = item["variants"][1]
    assert (v400["width"], v400["height"], v400["bytes"]) == (400, 300, 14000)
    assert item["exif"]["gps"] is True and item["exif"]["camera"] == "Apple iPhone 15 Pro"
    assert item["processingMs"] == 412 and item["worker"] == "3f2a9c1d"
    assert item["totalSeconds"] == 6 and item["thumb"] != item["full"]


def test_images_without_meta_fall_back_to_sizes_only(aws):
    _put_processed(aws, with_meta=False)
    item = call("GET", "/api/images")[1]["images"][0]
    assert item["original"] is None
    assert [v["bytes"] for v in item["variants"]] == [10, 10, 10]


def test_sample_copies_the_gps_photo_into_the_upload_prefix(aws):
    aws.put_object(Bucket="pp-up", Key="seed/sample-gps.jpg", Body=b"jpegbytes")
    status, body = call("POST", "/api/sample", {})
    assert status == 200 and body["key"].startswith("web/")
    assert body["key"].endswith("/Marina_Bay_4000x3000.jpg")
    copied = aws.get_object(Bucket="pp-up", Key=body["key"])
    assert copied["Body"].read() == b"jpegbytes" and copied["ContentType"] == "image/jpeg"
    assert call("POST", "/api/sample", {}, code="wrong")[0] == 401


def test_summary_totals_from_dynamodb(aws):
    ddb = boto3.resource("dynamodb", region_name=REGION)
    table = ddb.create_table(
        TableName="pp-table", BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "image_id", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "image_id", "AttributeType": "S"}])
    handler.TABLE_NAME, handler.ddb = "pp-table", ddb
    table.put_item(Item={"image_id": "a", "bytes": 2_000_000, "gps_found": True,
                         "duration_ms": 500,
                         "variants": [{"size": 150, "bytes": 3000},
                                      {"size": 400, "bytes": 12000}]})
    table.put_item(Item={"image_id": "b", "bytes": 1_000_000, "gps_found": False,
                         "duration_ms": 300,
                         "variants": [{"size": 150, "bytes": 2000}]})
    table.put_item(Item={"image_id": "legacy", "bytes": 5})  # older worker: counted, not summed
    status, body = call("GET", "/api/summary")
    assert status == 200
    assert (body["images"], body["detailed"]) == (3, 2)
    assert (body["originalBytes"], body["outputBytes"]) == (3_000_000, 17_000)
    assert body["gpsRemoved"] == 1 and body["processingMs"] == 800 and body["truncated"] is False
