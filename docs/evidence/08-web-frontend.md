# Web front end (dev, 2026-12-13)

URL pattern: `https://<api-id>.execute-api.ap-southeast-1.amazonaws.com` (`make web-url`). Access code: `make web-url`.

## `python scripts/web_e2e.py` against the live URL: 14/14 passed
```
PASS  page loads over HTTPS
PASS  security headers (CSP, nosniff, HSTS)
PASS  static /app.js
PASS  static /styles.css
PASS  no access code -> 401
PASS  wrong code -> 401
PASS  live status
PASS  non-image rejected by API
PASS  S3 rejects a tampered content type          (403)
PASS  upload via presigned POST                   (204)
PASS  image processed and listed                  (6 s)
PASS  thumbnail downloads as WebP
PASS  burst of 10 accepted
PASS  burst above the limit refused
```

## Other checks
- API Lambda: 10 unit tests (moto): auth, presigned POST conditions, validation, gallery, burst, status, static pages.
- Page logic: 16 headless DOM checks (`frontend/test`): status panel, upload with the file as the last form field,
  gallery, viewer, client-side validation, burst, wrong-code lock-out.
- Infrastructure: Checkov 0 failures (inline skips documented), `terraform validate` on dev and prod.

## Found while building it
- CloudFront could not be created: "Your account must be verified before you can add new CloudFront resources",
  so the Lambda serves the page (ADR 0006).
- `CopyObject` for the burst was denied because the seed object carries Terraform default tags; fixed with
  `TaggingDirective=REPLACE` rather than a broader role.
