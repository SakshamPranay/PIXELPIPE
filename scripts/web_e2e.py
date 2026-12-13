"""End-to-end test of the web front end over its public URL.

    python scripts/web_e2e.py --url https://xxxx.execute-api.ap-southeast-1.amazonaws.com --code <demo code>

Checks: page + security headers, access control, input validation, a real upload through the presigned
POST (including S3 rejecting a wrong content type), processing, gallery, live status and a burst.
Needs: pip install requests
"""

import argparse
import sys
import time
from pathlib import Path

import requests

SEED = Path(__file__).resolve().parent.parent / "frontend" / "seed" / "sample.jpg"
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}{('  ' + detail) if detail else ''}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--code", required=True)
    ap.add_argument("--timeout", type=int, default=240)
    args = ap.parse_args()
    base, hdr = args.url.rstrip("/"), {"x-demo-code": args.code}

    page = requests.get(base + "/", timeout=20)
    check("page loads over HTTPS", page.status_code == 200 and "PixelPipe" in page.text)
    csp = page.headers.get("content-security-policy", "")
    check("security headers (CSP, nosniff, HSTS)", "frame-ancestors 'none'" in csp
          and page.headers.get("x-content-type-options") == "nosniff"
          and "strict-transport-security" in page.headers)
    for path in ("/app.js", "/styles.css"):
        check(f"static {path}", requests.get(base + path, timeout=20).status_code == 200)

    check("no access code -> 401", requests.get(base + "/api/status", timeout=20).status_code == 401)
    check("wrong code -> 401", requests.get(base + "/api/status", headers={"x-demo-code": "nope"},
                                            timeout=20).status_code == 401)

    status = requests.get(base + "/api/status", headers=hdr, timeout=20).json()
    check("live status", {"queue", "workers"} <= status.keys(), str(status["workers"]))

    bad = requests.post(base + "/api/upload-url", headers=hdr, json={"filename": "evil.exe"}, timeout=20)
    check("non-image rejected by API", bad.status_code == 400)

    body = SEED.read_bytes()
    sig = requests.post(base + "/api/upload-url", headers=hdr, timeout=20,
                        json={"filename": "E2E Sunset.jpg", "size": len(body)}).json()
    wrong = dict(sig["fields"], **{"Content-Type": "text/html"})
    r = requests.post(sig["url"], data=wrong, files={"file": ("x.jpg", body, "text/html")}, timeout=60)
    check("S3 rejects a tampered content type", r.status_code == 403, f"status {r.status_code}")

    r = requests.post(sig["url"], data=sig["fields"], files={"file": ("E2E Sunset.jpg", body, "image/jpeg")},
                      timeout=60)
    check("upload via presigned POST", r.status_code in (200, 201, 204), f"status {r.status_code}")

    folder, started, found = sig["key"].split("/")[1], time.time(), None
    while time.time() - started < args.timeout and not found:
        imgs = requests.get(base + "/api/images?limit=48", headers=hdr, timeout=20).json()["images"]
        found = next((i for i in imgs if i["folder"] == folder), None)
        if not found:
            time.sleep(4)
    check("image processed and listed", bool(found), f"{int(time.time() - started)}s")
    if found:
        t = requests.get(found["thumb"], timeout=30)
        check("thumbnail downloads as WebP", t.status_code == 200 and t.content[:4] == b"RIFF"
              and b"WEBP" in t.content[:16], f"{len(t.content)} bytes")

    b = requests.post(base + "/api/burst", headers=hdr, json={"count": 10}, timeout=60)
    check("burst of 10 accepted", b.status_code == 200 and b.json().get("sent") == 10)
    check("burst above the limit refused",
          requests.post(base + "/api/burst", headers=hdr, json={"count": 500}, timeout=20).status_code == 400)

    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
