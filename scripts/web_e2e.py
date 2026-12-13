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


def prove_the_work(base: str, hdr: dict, timeout: int) -> None:
    """Process the bundled 4000x3000 phone-style photo and verify the result from the downloaded bytes."""
    r = requests.post(base + "/api/sample", headers=hdr, json={}, timeout=30)
    check("sample photo (GPS + camera EXIF) accepted", r.status_code == 200)
    if r.status_code != 200:
        return
    folder, started, item = r.json()["key"].split("/")[1], time.time(), None
    while time.time() - started < timeout and not (item and item.get("original")):
        imgs = requests.get(base + "/api/images?limit=24", headers=hdr, timeout=20).json()["images"]
        item = next((i for i in imgs if i["folder"] == folder), None)
        if not (item and item.get("original")):
            time.sleep(4)
    check("sample processed, comparison data present", bool(item and item.get("original")),
          f"{int(time.time() - started)}s")
    if not (item and item.get("original")):
        return
    o, v = item["original"], {x["size"]: x for x in item["variants"]}
    print(f"      original {o['width']}x{o['height']} {o['bytes'] / 1e6:.2f} MB {o['format']}")
    for size, x in sorted(v.items()):
        print(f"      {size:>4} px -> {x['width']}x{x['height']} {x['bytes'] / 1e3:.1f} KB "
              f"({100 * (1 - x['bytes'] / o['bytes']):.1f}% smaller)")
    check("original resolution recorded as 4000x3000", (o["width"], o["height"]) == (4000, 3000))
    check("three outputs, each far smaller than the original",
          sorted(v) == [150, 400, 800] and all(x["bytes"] < o["bytes"] / 10 for x in v.values()))
    check("long side of each output equals its size", all(max(x["width"], x["height"]) == k
                                                          for k, x in v.items()))
    check("API reports GPS and camera model were present", item["exif"]["gps"] is True
          and "iPhone" in item["exif"]["camera"])
    original = requests.get(o["url"], timeout=60).content
    check("original file really contains EXIF, GPS and camera model",
          b"Exif" in original[:300] and b"iPhone 15 Pro" in original, f"{len(original)} bytes")
    out = requests.get(v[800]["url"], timeout=60).content
    check("800 px output is WebP with NO EXIF and NO camera data",
          out[:4] == b"RIFF" and b"EXIF" not in out and b"iPhone" not in out)
    check("downloaded size matches the reported size", len(out) == v[800]["bytes"],
          f"{len(out)} vs {v[800]['bytes']}")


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

    prove_the_work(base, hdr, args.timeout)

    sm = requests.get(base + "/api/summary", headers=hdr, timeout=30).json()
    check("lifetime totals (images, bytes in/out, GPS removed)",
          sm["images"] >= 1 and sm["detailed"] >= 1 and sm["outputBytes"] < sm["originalBytes"] / 10
          and sm["gpsRemoved"] >= 1, f"{sm['images']} images, {sm['gpsRemoved']} with GPS removed")

    b = requests.post(base + "/api/burst", headers=hdr, json={"count": 10}, timeout=60)
    check("burst of 10 accepted", b.status_code == 200 and b.json().get("sent") == 10)
    check("burst above the limit refused",
          requests.post(base + "/api/burst", headers=hdr, json={"count": 5000}, timeout=20).status_code == 400)

    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
