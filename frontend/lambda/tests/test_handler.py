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
    assert call("POST", "/api/burst", {"count": 101})[0] == 400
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
