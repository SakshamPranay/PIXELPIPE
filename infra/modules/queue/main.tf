variable "name" { type = string }
variable "kms_key_arn" { type = string }
variable "uploads_bucket_id" { type = string }
variable "uploads_bucket_arn" { type = string }

variable "visibility_timeout_seconds" {
  description = "About 6x the typical processing time; must exceed the worst case"
  type        = number
  default     = 180
}

variable "max_receive_count" {
  type    = number
  default = 3
}

variable "image_suffixes" {
  type    = list(string)
  default = [".jpg", ".jpeg", ".png", ".webp"]
}

data "aws_caller_identity" "current" {}

locals {
  # S3 suffix filters are case-sensitive and phones produce .JPG
  all_suffixes = distinct(concat(var.image_suffixes, [for s in var.image_suffixes : upper(s)]))
}

resource "aws_sqs_queue" "dlq" {
  name                              = "${var.name}-jobs-dlq"
  message_retention_seconds         = 1209600
  kms_master_key_id                 = var.kms_key_arn
  kms_data_key_reuse_period_seconds = 300
}

resource "aws_sqs_queue" "jobs" {
  name                              = "${var.name}-jobs"
  visibility_timeout_seconds        = var.visibility_timeout_seconds
  receive_wait_time_seconds         = 20
  message_retention_seconds         = 345600
  kms_master_key_id                 = var.kms_key_arn
  kms_data_key_reuse_period_seconds = 300
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = var.max_receive_count
  })
}

data "aws_iam_policy_document" "queue" {
  statement {
    sid       = "AllowS3Notifications"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.jobs.arn]
    principals {
      type        = "Service"
      identifiers = ["s3.amazonaws.com"]
    }
    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [var.uploads_bucket_arn]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }

  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["sqs:*"]
    resources = [aws_sqs_queue.jobs.arn]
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

resource "aws_sqs_queue_policy" "jobs" {
  queue_url = aws_sqs_queue.jobs.id
  policy    = data.aws_iam_policy_document.queue.json
}

# Step 2 of the data flow: S3 ObjectCreated -> SQS
resource "aws_s3_bucket_notification" "uploads" {
  bucket = var.uploads_bucket_id

  dynamic "queue" {
    for_each = local.all_suffixes
    content {
      id            = "images-${queue.key}"
      queue_arn     = aws_sqs_queue.jobs.arn
      events        = ["s3:ObjectCreated:*"]
      filter_suffix = queue.value
    }
  }

  depends_on = [aws_sqs_queue_policy.jobs]
}

output "queue_url" { value = aws_sqs_queue.jobs.id }
output "queue_arn" { value = aws_sqs_queue.jobs.arn }
output "queue_name" { value = aws_sqs_queue.jobs.name }
output "dlq_arn" { value = aws_sqs_queue.dlq.arn }
output "dlq_url" { value = aws_sqs_queue.dlq.id }
output "dlq_name" { value = aws_sqs_queue.dlq.name }
