# Web front end: private S3 site behind CloudFront (OAC), same-origin /api/* to API Gateway -> Lambda.
# Browsers upload straight to S3 with short-lived presigned POSTs. Every API call needs the demo code.
variable "project" { type = string }
variable "environment" { type = string }
variable "region" { type = string }
variable "kms_key_arn" { type = string }
variable "uploads_bucket_id" { type = string }
variable "uploads_bucket_arn" { type = string }
variable "thumbs_bucket_id" { type = string }
variable "thumbs_bucket_arn" { type = string }
variable "queue_url" { type = string }
variable "queue_arn" { type = string }
variable "dlq_url" { type = string }
variable "dlq_arn" { type = string }
variable "cluster_name" { type = string }
variable "service_name" { type = string }

variable "force_destroy" {
  type    = bool
  default = false
}

variable "log_retention_days" {
  type    = number
  default = 7
}

variable "api_burst_limit" {
  type    = number
  default = 20
}

variable "api_rate_limit" {
  type    = number
  default = 10
}

data "aws_caller_identity" "current" {}

locals {
  name        = "${var.project}-${var.environment}"
  account_id  = data.aws_caller_identity.current.account_id
  site_dir    = "${path.module}/../../../frontend/site"
  seed_file   = "${path.module}/../../../frontend/seed/sample.jpg"
  lambda_src  = "${path.module}/../../../frontend/lambda/handler.py"
  service_arn = "arn:aws:ecs:${var.region}:${local.account_id}:service/${var.cluster_name}/${var.service_name}"
  mime = {
    html = "text/html; charset=utf-8", css = "text/css; charset=utf-8",
    js   = "application/javascript; charset=utf-8", svg = "image/svg+xml", png = "image/png", ico = "image/x-icon"
  }
}

# ------------------------------------------------------------------ demo access code (SSM SecureString)
resource "random_password" "code" {
  length  = 12
  special = false
  upper   = false # easy to read out loud in a demo
}

resource "aws_ssm_parameter" "code" {
  name   = "/${var.project}/${var.environment}/demo_code"
  type   = "SecureString"
  key_id = var.kms_key_arn
  value  = random_password.code.result
}

# ------------------------------------------------------------------ static site (private bucket)
resource "aws_s3_bucket" "site" {
  #checkov:skip=CKV_AWS_18:access logging not needed for a static demo site
  #checkov:skip=CKV_AWS_144:no cross-region replication for static assets
  #checkov:skip=CKV_AWS_145:public static assets; SSE-S3 is sufficient (OAC cannot use a customer key here)
  #checkov:skip=CKV2_AWS_62:event notifications not needed
  #checkov:skip=CKV_AWS_21:versioning not needed, files are rebuilt from the repo
  bucket        = "${var.project}-site-${var.environment}-${local.account_id}"
  force_destroy = var.force_destroy
}

resource "aws_s3_bucket_public_access_block" "site" {
  bucket                  = aws_s3_bucket.site.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "site" {
  bucket = aws_s3_bucket.site.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "site" {
  bucket = aws_s3_bucket.site.id
  rule {
    id     = "abort-multipart"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload { days_after_initiation = 7 }
  }
}

resource "aws_s3_object" "site" {
  for_each     = fileset(local.site_dir, "*")
  bucket       = aws_s3_bucket.site.id
  key          = each.value
  source       = "${local.site_dir}/${each.value}"
  etag         = filemd5("${local.site_dir}/${each.value}")
  content_type = lookup(local.mime, reverse(split(".", each.value))[0], "application/octet-stream")
}

# Sample photo used by the "scaling demo" burst button.
resource "aws_s3_object" "seed" {
  bucket       = var.uploads_bucket_id
  key          = "seed/sample.jpg"
  source       = local.seed_file
  etag         = filemd5(local.seed_file)
  content_type = "image/jpeg"
}

# ------------------------------------------------------------------ Lambda API
data "archive_file" "api" {
  type        = "zip"
  source_file = local.lambda_src
  output_path = "${path.module}/.build/api.zip"
}

resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/lambda/${local.name}-api"
  retention_in_days = var.log_retention_days
  kms_key_id        = var.kms_key_arn
}

data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "api" {
  name               = "${local.name}-api"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

data "aws_iam_policy_document" "api" {
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.api.arn}:*"]
  }
  statement {
    sid       = "PresignUploadsAndBurst"
    actions   = ["s3:PutObject"]
    resources = ["${var.uploads_bucket_arn}/web/*", "${var.uploads_bucket_arn}/burst/*"]
  }
  statement {
    sid       = "ReadSeed"
    actions   = ["s3:GetObject"]
    resources = ["${var.uploads_bucket_arn}/seed/*"]
  }
  statement {
    sid       = "ListThumbnails"
    actions   = ["s3:ListBucket"]
    resources = [var.thumbs_bucket_arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["web/*"]
    }
  }
  statement {
    sid       = "PresignThumbnailReads"
    actions   = ["s3:GetObject"]
    resources = ["${var.thumbs_bucket_arn}/web/*"]
  }
  statement {
    sid       = "UseDataKey"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [var.kms_key_arn]
  }
  statement {
    sid       = "ReadQueueDepth"
    actions   = ["sqs:GetQueueAttributes"]
    resources = [var.queue_arn, var.dlq_arn]
  }
  statement {
    sid       = "ReadWorkerCounts"
    actions   = ["ecs:DescribeServices"]
    resources = [local.service_arn]
  }
  statement {
    sid       = "ReadAccessCode"
    actions   = ["ssm:GetParameter"]
    resources = [aws_ssm_parameter.code.arn]
  }
}

resource "aws_iam_role_policy" "api" {
  name   = "least-privilege"
  role   = aws_iam_role.api.id
  policy = data.aws_iam_policy_document.api.json
}

resource "aws_lambda_function" "api" {
  #checkov:skip=CKV_AWS_50:X-Ray tracing not needed for a demo API
  #checkov:skip=CKV_AWS_115:reserved concurrency would consume the whole default account quota; API Gateway throttles instead
  #checkov:skip=CKV_AWS_116:synchronous API, errors are returned to the caller and logged
  #checkov:skip=CKV_AWS_117:needs no VPC resources; uses public AWS APIs
  #checkov:skip=CKV_AWS_173:environment variables hold names only, the secret is read from SSM
  #checkov:skip=CKV_AWS_272:code signing not required for this project
  function_name    = "${local.name}-api"
  role             = aws_iam_role.api.arn
  runtime          = "python3.12"
  handler          = "handler.handler"
  filename         = data.archive_file.api.output_path
  source_code_hash = data.archive_file.api.output_base64sha256
  timeout          = 15
  memory_size      = 256

  environment {
    variables = {
      UPLOADS_BUCKET = var.uploads_bucket_id
      THUMBS_BUCKET  = var.thumbs_bucket_id
      QUEUE_URL      = var.queue_url
      DLQ_URL        = var.dlq_url
      CLUSTER_NAME   = var.cluster_name
      SERVICE_NAME   = var.service_name
      CODE_PARAMETER = aws_ssm_parameter.code.name
      SEED_KEY       = "seed/sample.jpg"
    }
  }

  depends_on = [aws_cloudwatch_log_group.api, aws_iam_role_policy.api]
}

# ------------------------------------------------------------------ API Gateway (HTTP API)
resource "aws_cloudwatch_log_group" "apigw" {
  name              = "/aws/apigateway/${local.name}-api"
  retention_in_days = var.log_retention_days
  kms_key_id        = var.kms_key_arn
}

resource "aws_apigatewayv2_api" "api" {
  name          = "${local.name}-api"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_integration" "api" {
  api_id                 = aws_apigatewayv2_api.api.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.api.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "api" {
  #checkov:skip=CKV_AWS_309:every request is authorised in the Lambda by the demo access code (constant-time compare)
  api_id             = aws_apigatewayv2_api.api.id
  route_key          = "ANY /api/{proxy+}"
  target             = "integrations/${aws_apigatewayv2_integration.api.id}"
  authorization_type = "NONE"
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.api.id
  name        = "$default"
  auto_deploy = true

  default_route_settings {
    throttling_burst_limit = var.api_burst_limit
    throttling_rate_limit  = var.api_rate_limit
  }

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.apigw.arn
    format = jsonencode({
      requestId = "$context.requestId", ip = "$context.identity.sourceIp", method = "$context.httpMethod",
      path      = "$context.path", status = "$context.status", latency = "$context.responseLatency"
    })
  }
}

resource "aws_lambda_permission" "apigw" {
  statement_id  = "AllowApiGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.api.execution_arn}/*/*"
}

# ------------------------------------------------------------------ CloudFront
data "aws_cloudfront_cache_policy" "disabled" {
  name = "Managed-CachingDisabled"
}

data "aws_cloudfront_origin_request_policy" "all_viewer_except_host" {
  name = "Managed-AllViewerExceptHostHeader"
}

data "aws_cloudfront_response_headers_policy" "security" {
  name = "Managed-SecurityHeadersPolicy"
}

resource "aws_cloudfront_origin_access_control" "site" {
  name                              = "${local.name}-site"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

resource "aws_cloudfront_distribution" "this" {
  #checkov:skip=CKV_AWS_68:WAF costs about 5 USD/month; API throttling and the access code protect the demo
  #checkov:skip=CKV_AWS_86:access logging not needed for a demo
  #checkov:skip=CKV_AWS_174:default CloudFront certificate; a custom domain would enforce TLS 1.2
  #checkov:skip=CKV_AWS_310:single origin per path, failover not needed
  #checkov:skip=CKV_AWS_374:evaluators connect from anywhere; geo blocking would break the demo
  #checkov:skip=CKV2_AWS_42:no custom domain, so the default CloudFront certificate is used
  #checkov:skip=CKV2_AWS_32:response headers policy is attached
  #checkov:skip=CKV2_AWS_47:WAF not used (see CKV_AWS_68)
  enabled             = true
  comment             = "${local.name} PixelPipe web"
  default_root_object = "index.html"
  price_class         = "PriceClass_100"
  http_version        = "http2and3"

  origin {
    origin_id                = "site"
    domain_name              = aws_s3_bucket.site.bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.site.id
  }

  origin {
    origin_id   = "api"
    domain_name = replace(aws_apigatewayv2_api.api.api_endpoint, "https://", "")
    custom_origin_config {
      http_port              = 80
      https_port             = 443
      origin_protocol_policy = "https-only"
      origin_ssl_protocols   = ["TLSv1.2"]
    }
  }

  default_cache_behavior {
    target_origin_id           = "site"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = data.aws_cloudfront_cache_policy.disabled.id # tiny site; no stale files after a deploy
    response_headers_policy_id = data.aws_cloudfront_response_headers_policy.security.id
  }

  ordered_cache_behavior {
    path_pattern             = "/api/*"
    target_origin_id         = "api"
    viewer_protocol_policy   = "https-only"
    allowed_methods          = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods           = ["GET", "HEAD"]
    compress                 = true
    cache_policy_id          = data.aws_cloudfront_cache_policy.disabled.id
    origin_request_policy_id = data.aws_cloudfront_origin_request_policy.all_viewer_except_host.id
  }

  restrictions {
    geo_restriction { restriction_type = "none" }
  }

  viewer_certificate {
    cloudfront_default_certificate = true
  }
}

data "aws_iam_policy_document" "site" {
  statement {
    sid       = "AllowCloudFrontRead"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.site.arn}/*"]
    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = [aws_cloudfront_distribution.this.arn]
    }
  }
  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.site.arn, "${aws_s3_bucket.site.arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "site" {
  bucket     = aws_s3_bucket.site.id
  policy     = data.aws_iam_policy_document.site.json
  depends_on = [aws_s3_bucket_public_access_block.site]
}

# Browsers POST uploads directly to the uploads bucket from the CloudFront origin only.
resource "aws_s3_bucket_cors_configuration" "uploads" {
  bucket = var.uploads_bucket_id
  cors_rule {
    allowed_methods = ["POST"]
    allowed_origins = ["https://${aws_cloudfront_distribution.this.domain_name}"]
    allowed_headers = ["*"]
    max_age_seconds = 3000
  }
}

output "url" { value = "https://${aws_cloudfront_distribution.this.domain_name}" }
output "demo_code" {
  value     = random_password.code.result
  sensitive = true
}
output "api_function" { value = aws_lambda_function.api.function_name }
