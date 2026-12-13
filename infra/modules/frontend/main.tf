# Web front end: one HTTPS origin (API Gateway HTTP API -> Lambda) that serves the page and the /api/*.
# Browsers upload straight to S3 with short-lived presigned POSTs. Every API call needs the demo code.
# (CloudFront + a private S3 site is the production-style variant; new AWS accounts must be verified first.)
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
variable "table_name" { type = string }
variable "table_arn" { type = string }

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

# Sample photo used by the "scaling demo" burst button.
# 4000x3000 photo carrying GPS + camera EXIF, used by the "process a sample photo" button.
resource "aws_s3_object" "seed_gps" {
  bucket       = var.uploads_bucket_id
  key          = "seed/sample-gps.jpg"
  source       = "${path.module}/../../../frontend/seed/sample-gps.jpg"
  etag         = filemd5("${path.module}/../../../frontend/seed/sample-gps.jpg")
  content_type = "image/jpeg"
}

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
  output_path = "${path.module}/.build/api.zip"

  source {
    content  = file(local.lambda_src)
    filename = "handler.py"
  }

  dynamic "source" {
    for_each = fileset(local.site_dir, "*")
    content {
      content  = file("${local.site_dir}/${source.value}")
      filename = "site/${source.value}"
    }
  }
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
    sid       = "ReadSeedAndShowOriginals"
    actions   = ["s3:GetObject"]
    resources = ["${var.uploads_bucket_arn}/seed/*", "${var.uploads_bucket_arn}/web/*"]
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
    sid       = "ReadLifetimeTotals"
    actions   = ["dynamodb:Scan"]
    resources = [var.table_arn]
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
  timeout          = 30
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
      SAMPLE_KEY     = "seed/sample-gps.jpg"
      TABLE_NAME     = var.table_name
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
  #checkov:skip=CKV_AWS_309:every /api request is authorised in the Lambda by the demo access code (constant-time compare); the page itself is public
  api_id             = aws_apigatewayv2_api.api.id
  route_key          = "$default"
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

# Browsers POST uploads directly to the uploads bucket, from this API origin only.
resource "aws_s3_bucket_cors_configuration" "uploads" {
  bucket = var.uploads_bucket_id
  cors_rule {
    allowed_methods = ["POST"]
    allowed_origins = [aws_apigatewayv2_api.api.api_endpoint]
    allowed_headers = ["*"]
    max_age_seconds = 3000
  }
}

output "url" { value = aws_apigatewayv2_api.api.api_endpoint }
output "demo_code" {
  value     = random_password.code.result
  sensitive = true
}
output "api_function" { value = aws_lambda_function.api.function_name }
