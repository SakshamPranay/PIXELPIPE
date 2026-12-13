# Original vs thumbnails (dev, 2026-12-13)

Run by `python scripts/web_e2e.py` against the live URL, using the bundled sample photo
(`frontend/seed/sample-gps.jpg`, built by `scripts/make_seed_photo.py`): a 4000 x 3000 JPEG with an iPhone 15 Pro
camera model, a capture time and a GPS point (a public landmark, not a private place).

| | Resolution | File size | Format | vs original |
|---|---|---|---|---|
| **Original** | 4000 x 3000 (12 MP) | 2.91 MB | JPEG | |
| 800 px output | 800 x 600 | 29.5 KB | WebP | 99.0% smaller |
| 400 px output | 400 x 300 | 12.9 KB | WebP | 99.6% smaller |
| 150 px output | 150 x 113 | 2.4 KB | WebP | 99.9% smaller |

## Verified from the downloaded bytes (not from the API's claims)
- The original file contains the `Exif` header and the string `iPhone 15 Pro`: yes.
- The 800 px output is a WebP (`RIFF`) with **no** `EXIF` chunk and **no** camera string: yes.
- The downloaded size equals the size the API reported (29546 bytes): yes.
- The long side of every output equals its name (150/400/800): no upscaling, aspect ratio kept.
- Resized in about 0.4 to 0.7 s on a 0.5 vCPU Fargate task; about 6 s from upload to ready when a worker is already running.

## Where the numbers come from
The worker writes `meta.json` next to the thumbnails (original dimensions, bytes, format, what EXIF it contained,
each output's dimensions and bytes, processing time, worker id) and the same facts into DynamoDB. The web API
reads `meta.json` and signs short-lived links for the original and the outputs; the page draws the comparison.
Screenshot the before/after dialog for the demo: click **Process sample photo**, then click the finished image.
