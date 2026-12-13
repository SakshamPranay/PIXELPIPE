"""Upload a corrupt .jpg: it fails 3 times, lands in the DLQ and raises the SNS alarm email."""

import argparse
import uuid

from common import names

parser = argparse.ArgumentParser()
parser.add_argument("--env", default="dev")
parser.add_argument("--region", default=None)
args = parser.parse_args()

n = names(args.env, args.region)
key = f"poison/{uuid.uuid4().hex}.jpg"
n["session"].client("s3").put_object(Bucket=n["uploads"], Key=key, Body=b"this is not an image")
print(f"uploaded corrupt file s3://{n['uploads']}/{key}")
print("expect: 3 failed attempts (~3 x visibility timeout), then the DLQ alarm email.")
