variable "project" { type = string }
variable "environment" { type = string }
variable "region" { type = string }
variable "kms_key_arn" { type = string }
variable "queue_name" { type = string }
variable "dlq_name" { type = string }
variable "cluster_name" { type = string }
variable "service_name" { type = string }
variable "max_tasks" { type = number }

variable "alert_email" {
  description = "Email for alarm notifications (confirm the subscription email!)"
  type        = string
  default     = ""
}

variable "oldest_message_age_seconds" {
  type    = number
  default = 300
}

variable "error_threshold" {
  type    = number
  default = 5
}

locals {
  name = "${var.project}-${var.environment}"
}

resource "aws_sns_topic" "alerts" {
  name              = "${local.name}-alerts"
  kms_master_key_id = var.kms_key_arn
}

resource "aws_sns_topic_subscription" "email" {
  count     = var.alert_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# ------------------------------------------------------------------ alarms
resource "aws_cloudwatch_metric_alarm" "dlq_not_empty" {
  alarm_name          = "${local.name}-dlq-not-empty"
  alarm_description   = "A message failed maxReceiveCount times and landed in the DLQ (poison image). See docs/runbook.md"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = var.dlq_name }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "oldest_message_age" {
  alarm_name          = "${local.name}-oldest-message-age"
  alarm_description   = "Messages are waiting longer than ${var.oldest_message_age_seconds}s: workers are not keeping up"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateAgeOfOldestMessage"
  dimensions          = { QueueName = var.queue_name }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 2
  threshold           = var.oldest_message_age_seconds
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "worker_errors" {
  alarm_name          = "${local.name}-worker-errors"
  alarm_description   = "Worker ProcessingErrors above ${var.error_threshold} in 5 minutes"
  namespace           = "PixelPipe"
  metric_name         = "ProcessingErrors"
  dimensions          = { Environment = var.environment }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = var.error_threshold
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "tasks_at_max" {
  alarm_name          = "${local.name}-tasks-at-max"
  alarm_description   = "Running at max_tasks (${var.max_tasks}) for 10 minutes: consider raising the cap"
  namespace           = "ECS/ContainerInsights"
  metric_name         = "RunningTaskCount"
  dimensions          = { ClusterName = var.cluster_name, ServiceName = var.service_name }
  statistic           = "Average"
  period              = 60
  evaluation_periods  = 10
  datapoints_to_alarm = 10
  threshold           = var.max_tasks
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

# ------------------------------------------------------------------ dashboard
locals {
  w      = 12
  h      = 6
  common = { region = var.region, period = 60, view = "timeSeries" }
}

resource "aws_cloudwatch_dashboard" "this" {
  dashboard_name = local.name
  dashboard_body = jsonencode({
    widgets = [
      {
        type = "metric", x = 0, y = 0, width = local.w, height = local.h
        properties = merge(local.common, {
          title = "Queue backlog (drives autoscaling)"
          stat  = "Maximum"
          metrics = [
            ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", var.queue_name, { label = "Visible" }],
            ["AWS/SQS", "ApproximateNumberOfMessagesNotVisible", "QueueName", var.queue_name, { label = "In flight" }],
          ]
        })
      },
      {
        type = "metric", x = 12, y = 0, width = local.w, height = local.h
        properties = merge(local.common, {
          title = "Running workers vs cap"
          stat  = "Average"
          metrics = [
            ["ECS/ContainerInsights", "RunningTaskCount", "ClusterName", var.cluster_name, "ServiceName", var.service_name, { label = "Running tasks" }],
            ["ECS/ContainerInsights", "DesiredTaskCount", "ClusterName", var.cluster_name, "ServiceName", var.service_name, { label = "Desired tasks" }],
          ]
        })
      },
      {
        type = "metric", x = 0, y = 6, width = local.w, height = local.h
        properties = merge(local.common, {
          title = "Age of oldest message (s) and DLQ depth"
          stat  = "Maximum"
          metrics = [
            ["AWS/SQS", "ApproximateAgeOfOldestMessage", "QueueName", var.queue_name, { label = "Oldest message age (s)" }],
            ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", var.dlq_name, { label = "DLQ depth", yAxis = "right" }],
          ]
        })
      },
      {
        type = "metric", x = 12, y = 6, width = local.w, height = local.h
        properties = merge(local.common, {
          title = "Processing latency per image (ms)"
          metrics = [
            ["PixelPipe", "ProcessingLatencyMs", "Environment", var.environment, { stat = "p50", label = "p50" }],
            ["PixelPipe", "ProcessingLatencyMs", "Environment", var.environment, { stat = "p95", label = "p95" }],
          ]
        })
      },
      {
        type = "metric", x = 0, y = 12, width = local.w, height = local.h
        properties = merge(local.common, {
          title = "Images processed and errors"
          stat  = "Sum"
          metrics = [
            ["PixelPipe", "ImagesProcessed", "Environment", var.environment, { label = "Processed" }],
            ["PixelPipe", "ProcessingErrors", "Environment", var.environment, { label = "Errors", color = "#d62728" }],
          ]
        })
      },
      {
        type = "metric", x = 12, y = 12, width = local.w, height = local.h
        properties = merge(local.common, {
          title = "Worker CPU and memory (%)"
          stat  = "Average"
          metrics = [
            ["AWS/ECS", "CPUUtilization", "ClusterName", var.cluster_name, "ServiceName", var.service_name, { label = "CPU" }],
            ["AWS/ECS", "MemoryUtilization", "ClusterName", var.cluster_name, "ServiceName", var.service_name, { label = "Memory" }],
          ]
        })
      },
    ]
  })
}

output "sns_topic_arn" { value = aws_sns_topic.alerts.arn }
output "dashboard_name" { value = aws_cloudwatch_dashboard.this.dashboard_name }
