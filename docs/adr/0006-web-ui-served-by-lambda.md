# ADR 0006: Web UI served by API Gateway + Lambda (not CloudFront)
**Status:** accepted

**Context:** The pipeline needed a front end to demonstrate uploads, the gallery and live scaling. The first design
was a private S3 bucket behind CloudFront. A new AWS account must be verified by AWS Support before CloudFront
resources can be created (`CreateDistribution` returned AccessDenied: "Your account must be verified"), and
the evaluation could not wait for that.

**Decision:** One HTTPS origin: an API Gateway HTTP API with a Lambda that serves the static page (a fixed
whitelist of three files, strict CSP, HSTS, nosniff) and the JSON API. Browsers upload directly to S3 with a
short-lived presigned POST limited to image types and 10 MB; the Lambda never handles image bytes. Every `/api`
call needs a demo access code, stored as an SSM SecureString and compared in constant time. The API is throttled
(10 req/s, burst 20) and the burst endpoint is capped at 1000 copies. The whole module is off unless
`enable_frontend = true`.

**Consequences:** No public bucket, no extra service to verify, about 27 s to deploy. The trade-offs: no CDN
caching or custom domain, and the API Gateway default hostname. The production-style variant (private S3 +
CloudFront with an origin access control, optionally WAF) is a drop-in replacement once the account is verified.
