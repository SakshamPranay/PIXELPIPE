"""End-to-end smoke test: upload 1 image, expect 3 thumbnails and a DONE item.

    python scripts/smoke.py --env dev [--timeout 480]

Used locally (`make smoke`), in CI after every deploy, and in the demo. The default
timeout allows for scale-from-zero (alarm evaluation + Fargate start, typically 2-4 min).
"""

import argparse
import sys
import time
import uuid

from botocore.exceptions import ClientError
from common import names, sample_jpeg


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", default="dev")
    parser.add_argument("--region", default=None)
    parser.add_argument("--timeout", type=int, default=480)
    args = parser.parse_args()

    n = names(args.env, args.region)
    s3 = n["session"].client("s3")
    table = n["session"].resource("dynamodb").Table(n["table"])
    key = f"smoke/{uuid.uuid4().hex}.jpg"
    # ETag comes from the PUT response: the deploy role may not HeadObject (least privilege)
    put = s3.put_object(Bucket=n["uploads"], Key=key, Body=sample_jpeg(1600, 1200))
    etag = put["ETag"].strip('"')
    item_id = f"{n['uploads']}/{key}#{etag}"
    print(f"uploaded s3://{n['uploads']}/{key}; waiting up to {args.timeout}s ...")

    stem = key.rsplit(".", 1)[0]
    deadline = time.time() + args.timeout
    while time.time() < deadline:
        item = table.get_item(Key={"image_id": item_id}, ConsistentRead=True).get("Item")
        if item and item.get("status") == "DONE":
            missing = []
            for size in item["sizes"]:
                try:
                    s3.head_object(Bucket=n["thumbs"], Key=f"{stem}/{size}.webp")
                except ClientError:
                    missing.append(size)
            if missing or len(item["sizes"]) != 3:
                print(f"FAIL: item DONE but thumbnails missing {missing}")
                return 1
            print(f"PASS: 3 thumbnails + DynamoDB item DONE in {item['duration_ms']} ms "
                  f"(worker {item['worker_task_id']})")
            return 0
        time.sleep(10)
    print("FAIL: timed out waiting for the image to be processed")
    return 1


if __name__ == "__main__":
    sys.exit(main())
