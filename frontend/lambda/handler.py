"""PixelPipe web API (API Gateway HTTP API -> Lambda).

GET / (plus /app.js and /styles.css) serves the web page itself: one HTTPS origin.
API routes (all need the demo code in the `x-demo-code` header):
  POST /api/upload-url   presigned POST for the uploads bucket (image types, max 10 MB, 5 min)
  GET  /api/images       newest processed images with short-lived presigned thumbnail URLs
  GET  /api/status       queue depth, in-flight, DLQ depth and ECS worker counts (live scaling)
  POST /api/burst        server-side copies of a seed image to show scale-out (max 1000)
  POST /api/sample       process a bundled 4000x3000 photo that has GPS + camera EXIF
  GET  /api/summary      lifetime totals: images, bytes in/out, GPS removed
The browser uploads straight to S3; this function never handles image bytes.
"""

from __future__ import annotations

import base64
import hmac
import json
import os
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

REGION = os.environ.get("AWS_REGION", "ap-southeast-1")
UPLOADS = os.environ.get("UPLOADS_BUCKET", "")
THUMBS = os.environ.get("THUMBS_BUCKET", "")
QUEUE_URL = os.environ.get("QUEUE_URL", "")
DLQ_URL = os.environ.get("DLQ_URL", "")
CLUSTER = os.environ.get("CLUSTER_NAME", "")
SERVICE = os.environ.get("SERVICE_NAME", "")
CODE_PARAM = os.environ.get("CODE_PARAMETER", "")
SEED_KEY = os.environ.get("SEED_KEY", "seed/sample.jpg")
SAMPLE_KEY = os.environ.get("SAMPLE_KEY", "seed/sample-gps.jpg")
TABLE_NAME = os.environ.get("TABLE_NAME", "")
MAX_BYTES = 10 * 1024 * 1024
BURST_MAX = 1000
TYPES = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}

s3 = boto3.client("s3", region_name=REGION, config=Config(signature_version="s3v4"))
sqs = boto3.client("sqs", region_name=REGION)
ecs = boto3.client("ecs", region_name=REGION)
ssm = boto3.client("ssm", region_name=REGION)
ddb = boto3.resource("dynamodb", region_name=REGION)
_code_cache: dict[str, str] = {}


def _code() -> str:
    if "v" not in _code_cache:
        param = ssm.get_parameter(Name=CODE_PARAM, WithDecryption=True)
        _code_cache["v"] = param["Parameter"]["Value"]
    return _code_cache["v"]


# In Lambda the pages are packaged under site/ next to this file; tests point SITE_DIR elsewhere.
_HERE = os.path.dirname(os.path.abspath(__file__))
SITE_DIR = os.environ.get("SITE_DIR") or os.path.join(_HERE, "site")
STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/index.html": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "application/javascript; charset=utf-8"),
          "/styles.css": ("styles.css", "text/css; charset=utf-8")}
SECURITY_HEADERS = {
    "content-security-policy": ("default-src 'self'; "
                                "img-src 'self' data: https://*.amazonaws.com "
                                "https://raw.githubusercontent.com; "
                                "connect-src 'self' https://*.amazonaws.com; base-uri 'none'; "
                                "form-action 'self'; frame-ancestors 'none'"),
    "x-content-type-options": "nosniff", "referrer-policy": "no-referrer",
    "strict-transport-security": "max-age=63072000; includeSubDomains",
    "cache-control": "no-cache",
}


def static_page(path: str) -> dict:
    entry = STATIC.get(path)  # whitelist: no user-controlled file paths
    if entry is None:
        return _resp(404, {"error": "not found"})
    with open(os.path.join(SITE_DIR, entry[0]), encoding="utf-8") as handle:
        return {"statusCode": 200, "headers": {"content-type": entry[1], **SECURITY_HEADERS},
                "body": handle.read()}


def _resp(status: int, body: dict) -> dict:
    return {"statusCode": status,
            "headers": {"content-type": "application/json", "cache-control": "no-store"},
            "body": json.dumps(body)}


def _body(event: dict) -> dict:
    raw = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def safe_name(filename: str) -> str | None:
    """Keep [A-Za-z0-9._-], require an image extension; returns None if not acceptable."""
    base = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.basename(str(filename)))[-80:].lstrip(".")
    ext = base.rsplit(".", 1)[-1].lower() if "." in base else ""
    stem = base.rsplit(".", 1)[0] if "." in base else base
    if ext not in TYPES or not stem:
        return None
    return f"{stem}.{ext}"


def upload_url(event: dict) -> dict:
    data = _body(event)
    name = safe_name(data.get("filename", ""))
    if not name:
        return _resp(400, {"error": "Only .jpg, .jpeg, .png or .webp files are accepted."})
    ctype = TYPES[name.rsplit(".", 1)[1].lower()]
    if data.get("contentType") and data["contentType"] != ctype:
        return _resp(400, {"error": "Content type does not match the file extension."})
    if int(data.get("size") or 0) > MAX_BYTES:
        return _resp(400, {"error": "Maximum file size is 10 MB."})
    key = f"web/{datetime.now(UTC):%Y%m%d%H%M%S}-{uuid.uuid4().hex[:8]}/{name}"
    post = s3.generate_presigned_post(
        UPLOADS, key, Fields={"Content-Type": ctype},
        Conditions=[["content-length-range", 1, MAX_BYTES], {"Content-Type": ctype}],
        ExpiresIn=300)
    return _resp(200, {"url": post["url"], "fields": post["fields"], "key": key,
                       "maxBytes": MAX_BYTES})


def _load_meta(key: str | None) -> dict | None:
    if not key:
        return None
    try:
        return json.loads(s3.get_object(Bucket=THUMBS, Key=key)["Body"].read())
    except (ClientError, ValueError):
        return None


def _uploaded_at(folder: str) -> datetime | None:
    try:  # folder = <YYYYmmddHHMMSS>-<id>, written by upload_url()
        return datetime.strptime(folder[:14], "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    except ValueError:
        return None


def _presign(bucket: str, key: str) -> str:
    return s3.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": key},
                                     ExpiresIn=900)


def _describe(prefix: str, entry: dict, meta: dict | None) -> dict:
    _, folder, name = prefix.split("/")
    sizes = entry["sizes"]
    if meta:
        variants = [{"size": v["size"], "width": v["width"], "height": v["height"],
                     "bytes": v["bytes"], "url": _presign(THUMBS, v["key"])}
                    for v in meta["variants"] if v["key"] in sizes.values()]
    else:  # processed by an older worker: sizes only, no original details
        variants = [{"size": int(s), "width": None, "height": None,
                     "bytes": entry["bytes"].get(s), "url": _presign(THUMBS, k)}
                    for s, k in sorted(sizes.items(), key=lambda kv: int(kv[0]))]
    by_size = {v["size"]: v for v in variants}
    item = {"id": prefix, "name": name, "folder": folder, "variants": variants,
            "thumb": by_size[400]["url"], "full": by_size[800]["url"],
            "modified": entry["modified"].isoformat(), "original": None}
    if meta:
        uploaded = _uploaded_at(folder)
        processed_at = datetime.fromisoformat(meta["processed_at"])
        item.update({
            "original": {**meta["original"], "url": _presign(UPLOADS, meta["source_key"])},
            "exif": meta["exif"], "outputFormat": meta["format"],
            "processingMs": meta["processing_ms"], "worker": meta["worker"][:8],
            "processedAt": meta["processed_at"],
            "uploadedAt": uploaded.isoformat() if uploaded else None,
            "totalSeconds": (max(0, round((processed_at - uploaded).total_seconds()))
                             if uploaded else None),
        })
    return item


def images(event: dict) -> dict:
    params = event.get("queryStringParameters") or {}
    limit = max(1, min(int(params.get("limit", 12) or 12), 24))
    found: dict[str, dict] = {}
    paginator = s3.get_paginator("list_objects_v2")
    for page_no, page in enumerate(paginator.paginate(Bucket=THUMBS, Prefix="web/")):
        for obj in page.get("Contents", []):
            parts = obj["Key"].split("/")  # web/<stamp-id>/<stem>/<size>.webp | meta.json
            if len(parts) != 4:
                continue
            prefix = "/".join(parts[:3])
            entry = found.setdefault(prefix, {"sizes": {}, "bytes": {}, "meta": None,
                                              "modified": obj["LastModified"]})
            if parts[3] == "meta.json":
                entry["meta"] = obj["Key"]
            elif parts[3].endswith(".webp"):
                entry["sizes"][parts[3][:-5]] = obj["Key"]
                entry["bytes"][parts[3][:-5]] = obj["Size"]
            entry["modified"] = max(entry["modified"], obj["LastModified"])
        if page_no >= 2:
            break
    ready = [(p, e) for p, e in found.items() if "400" in e["sizes"] and "800" in e["sizes"]]
    ready.sort(key=lambda item: item[1]["modified"], reverse=True)
    top = ready[:limit]
    with ThreadPoolExecutor(max_workers=8) as pool:
        metas = list(pool.map(lambda pe: _load_meta(pe[1]["meta"]), top))
    described = [_describe(p, e, m) for (p, e), m in zip(top, metas, strict=True)]
    return _resp(200, {"images": described})


def sample(_event: dict) -> dict:
    """Copy the bundled photo (it carries GPS + camera EXIF) into the upload prefix."""
    folder = f"{datetime.now(UTC):%Y%m%d%H%M%S}-{uuid.uuid4().hex[:8]}"
    key = f"web/{folder}/Marina_Bay_4000x3000.jpg"
    s3.copy_object(Bucket=UPLOADS, Key=key, CopySource={"Bucket": UPLOADS, "Key": SAMPLE_KEY},
                   TaggingDirective="REPLACE", MetadataDirective="REPLACE",
                   ContentType="image/jpeg")
    return _resp(200, {"key": key})


def _depth(url: str) -> tuple[int, int]:
    attrs = sqs.get_queue_attributes(
        QueueUrl=url, AttributeNames=["ApproximateNumberOfMessages",
                                      "ApproximateNumberOfMessagesNotVisible"])["Attributes"]
    visible = int(attrs["ApproximateNumberOfMessages"])
    return visible, int(attrs["ApproximateNumberOfMessagesNotVisible"])


def status(_event: dict) -> dict:
    visible, in_flight = _depth(QUEUE_URL)
    dlq_visible, _ = _depth(DLQ_URL)
    svc = ecs.describe_services(cluster=CLUSTER, services=[SERVICE])["services"][0]
    return _resp(200, {"queue": {"waiting": visible, "inFlight": in_flight, "failed": dlq_visible},
                       "workers": {"running": svc["runningCount"], "desired": svc["desiredCount"],
                                   "pending": svc["pendingCount"]},
                       "time": datetime.now(UTC).isoformat()})


def summary(_event: dict) -> dict:
    """Lifetime totals from the DynamoDB metadata table (bounded scan: 5 pages)."""
    table = ddb.Table(TABLE_NAME)
    totals = {"images": 0, "detailed": 0, "originalBytes": 0, "outputBytes": 0, "gpsRemoved": 0,
              "processingMs": 0}
    kwargs = {"ProjectionExpression": "#b, variants, gps_found, duration_ms",
              "ExpressionAttributeNames": {"#b": "bytes"}}
    truncated = False
    for page_no in range(5):
        page = table.scan(**kwargs)
        for item in page.get("Items", []):
            totals["images"] += 1
            if item.get("variants"):  # items written by the current worker carry full details
                totals["detailed"] += 1
                totals["originalBytes"] += int(item["bytes"])
                totals["outputBytes"] += sum(int(v["bytes"]) for v in item["variants"])
                totals["gpsRemoved"] += 1 if item.get("gps_found") else 0
                totals["processingMs"] += int(item.get("duration_ms", 0))
        if "LastEvaluatedKey" not in page:
            break
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
        truncated = page_no == 4
    return _resp(200, {**totals, "truncated": truncated})


def burst(event: dict) -> dict:
    try:
        count = int(_body(event).get("count", 25))
    except (TypeError, ValueError):
        return _resp(400, {"error": "count must be a number"})
    if not 1 <= count <= BURST_MAX:
        return _resp(400, {"error": f"count must be between 1 and {BURST_MAX}"})
    batch = datetime.now(UTC).strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:6]

    def copy(i: int) -> None:
        # TaggingDirective=REPLACE: skip copying the seed's tags (needs extra permissions)
        s3.copy_object(Bucket=UPLOADS, Key=f"burst/{batch}/img-{i:03d}.jpg",
                       CopySource={"Bucket": UPLOADS, "Key": SEED_KEY}, TaggingDirective="REPLACE")

    with ThreadPoolExecutor(max_workers=20) as pool:
        list(pool.map(copy, range(count)))
    return _resp(200, {"sent": count, "batch": batch})


ROUTES = {("POST", "/api/upload-url"): upload_url, ("GET", "/api/images"): images,
          ("GET", "/api/status"): status, ("POST", "/api/burst"): burst,
          ("POST", "/api/sample"): sample, ("GET", "/api/summary"): summary}


def handler(event: dict, _context=None) -> dict:
    http = event.get("requestContext", {}).get("http", {})
    method, path = http.get("method", ""), event.get("rawPath", "")
    if not path.startswith("/api/"):
        if method in ("GET", "HEAD"):
            return static_page(path)
        return _resp(404, {"error": "not found"})
    route = ROUTES.get((method, path))
    if route is None:
        return _resp(404, {"error": "not found"})
    provided = (event.get("headers") or {}).get("x-demo-code", "")
    if not hmac.compare_digest(provided.encode(), _code().encode()):
        return _resp(401, {"error": "Invalid or missing access code."})
    try:
        return route(event)
    except Exception as exc:  # noqa: BLE001 - never leak internals to the browser
        print(json.dumps({"level": "ERROR", "error": str(exc), "type": type(exc).__name__}))
        return _resp(500, {"error": "Something went wrong. Please try again."})
