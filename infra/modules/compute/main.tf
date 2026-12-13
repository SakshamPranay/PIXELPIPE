variable "project" { type = string }
variable "environment" { type = string }
variable "region" { type = string }

variable "private_subnet_ids" { type = list(string) }
variable "worker_sg_id" { type = string }
variable "ecr_repository_url" { type = string }
variable "ecr_repository_arn" { type = string }
variable "kms_key_arn" { type = string }
variable "queue_url" { type = string }
variable "queue_arn" { type = string }
variable "queue_name" { type = string }
variable "uploads_bucket_id" { type = string }
variable "uploads_bucket_arn" { type = string }
variable "thumbs_bucket_id" { type = string }
variable "thumbs_bucket_arn" { type = string }
variable "table_name" { type = string }
variable "table_arn" { type = string }

variable "image_tag" {
  description = "Only used on first apply; CI registers new task-definition revisions afterwards"
  type        = string
  default     = "bootstrap"
}

variable "cpu" {
  type    = number
  default = 512
}

variable "memory" {
  type    = number
  default = 1024
}

variable "min_tasks" {
  description = "0 = scale to zero when idle"
  type        = number
  default     = 0
}

variable "max_tasks" {
  type    = number
  default = 10
}

variable "scaling_steps" {
  description = "Backlog (ApproximateNumberOfMessagesVisible) at or above `threshold` => exactly `tasks` workers"
  type        = list(object({ threshold = number, tasks = number }))
  default = [
    { threshold = 1, tasks = 1 },
    { threshold = 50, tasks = 3 },
    { threshold = 200, tasks = 6 },
    { threshold = 500, tasks = 10 },
  ]
}

variable "scale_in_minutes" {
  description = "Minutes of empty queue (visible + in flight) before scaling in"
  type        = number
  default     = 5
}

variable "on_demand_base" {
  description = "Tasks always placed on on-demand Fargate (rest favour Spot)"
  type        = number
  default     = 1
}

variable "spot_weight" {
  description = "Relative share of tasks on Fargate Spot (0 disables Spot)"
  type        = number
  default     = 3
}

variable "log_retention_days" {
  type    = number
  default = 7
}

variable "thumbnail_sizes" {
  type    = string
  default = "150,400,800"
}

variable "webhook_url" {
  type    = string
  default = ""
}

variable "deploy_error_threshold" {
  description = "ProcessingErrors per 2 minutes that fail a deployment (alarm-based rollback)"
  type        = number
  default     = 10
}

locals {
  name      = "${var.project}-${var.environment}"
  base_step = var.scaling_steps[0].threshold
  step_adjustments = [
    for i, s in var.scaling_steps : {
      lower = s.threshold - local.base_step
      upper = i + 1 < length(var.scaling_steps) ? var.scaling_steps[i + 1].threshold - local.base_step : null
      tasks = min(s.tasks, var.max_tasks)
    }
  ]
}

data "aws_caller_identity" "current" {}

# ---------------------------------------------------------------- config (SSM)
resource "aws_ssm_parameter" "sizes" {
  name   = "/${var.project}/${var.environment}/thumbnail_sizes"
  type   = "SecureString"
  key_id = var.kms_key_arn
  value  = var.thumbnail_sizes
}

resource "random_password" "webhook_token" {
  length  = 40
  special = false
}

resource "aws_ssm_parameter" "webhook_token" {
  name   = "/${var.project}/${var.environment}/webhook_token"
  type   = "SecureString"
  key_id = var.kms_key_arn
  value  = random_password.webhook_token.result
}

# ---------------------------------------------------------------- logs + cluster
resource "aws_cloudwatch_log_group" "worker" {
  name              = "/ecs/${local.name}-worker"
  retention_in_days = var.log_retention_days
  kms_key_id        = var.kms_key_arn
}

resource "aws_ecs_cluster" "this" {
  name = local.name
  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

resource "aws_ecs_cluster_capacity_providers" "this" {
  cluster_name       = aws_ecs_cluster.this.name
  capacity_providers = ["FARGATE", "FARGATE_SPOT"]
}

# ---------------------------------------------------------------- IAM
data "aws_iam_policy_document" "ecs_tasks_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }
}

# Execution role: used by the ECS agent to start the task (pull image, write logs, read config).
resource "aws_iam_role" "exec" {
  name               = "${local.name}-task-exec"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_assume.json
}

data "aws_iam_policy_document" "exec" {
  statement {
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }
  statement {
    actions   = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability"]
    resources = [var.ecr_repository_arn]
  }
  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.worker.arn}:*"]
  }
  statement {
    actions   = ["ssm:GetParameters"]
    resources = [aws_ssm_parameter.sizes.arn, aws_ssm_parameter.webhook_token.arn]
  }
  statement {
    actions   = ["kms:Decrypt"]
    resources = [var.kms_key_arn]
  }
}

resource "aws_iam_role_policy" "exec" {
  name   = "least-privilege"
  role   = aws_iam_role.exec.id
  policy = data.aws_iam_policy_document.exec.json
}

# Task role: what the worker code itself may do. Exact ARNs only.
resource "aws_iam_role" "task" {
  name               = "${local.name}-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_assume.json
}

data "aws_iam_policy_document" "task" {
  statement {
    sid       = "ConsumeQueue"
    actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:ChangeMessageVisibility", "sqs:GetQueueAttributes"]
    resources = [var.queue_arn]
  }
  statement {
    sid       = "ReadUploads"
    actions   = ["s3:GetObject"]
    resources = ["${var.uploads_bucket_arn}/*"]
  }
  statement {
    sid       = "WriteThumbnails"
    actions   = ["s3:PutObject"]
    resources = ["${var.thumbs_bucket_arn}/*"]
  }
  statement {
    sid       = "RecordMetadata"
    actions   = ["dynamodb:PutItem", "dynamodb:GetItem"]
    resources = [var.table_arn]
  }
  statement {
    sid       = "UseDataKey"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [var.kms_key_arn]
  }
}

resource "aws_iam_role_policy" "task" {
  name   = "least-privilege"
  role   = aws_iam_role.task.id
  policy = data.aws_iam_policy_document.task.json
}

# ---------------------------------------------------------------- task definition + service
resource "aws_ecs_task_definition" "worker" {
  family                   = "${local.name}-worker"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.cpu
  memory                   = var.memory
  execution_role_arn       = aws_iam_role.exec.arn
  task_role_arn            = aws_iam_role.task.arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  # Fargate has no tmpfs; a bind volume gives the read-only container a writable /scratch
  # (the image declares VOLUME /scratch owned by the non-root user).
  volume { name = "scratch" }

  container_definitions = jsonencode([{
    name                   = "worker"
    image                  = "${var.ecr_repository_url}:${var.image_tag}"
    essential              = true
    readonlyRootFilesystem = true
    stopTimeout            = 120
    environment = [
      { name = "QUEUE_URL", value = var.queue_url },
      { name = "UPLOADS_BUCKET", value = var.uploads_bucket_id },
      { name = "THUMBS_BUCKET", value = var.thumbs_bucket_id },
      { name = "TABLE_NAME", value = var.table_name },
      { name = "ENVIRONMENT", value = var.environment },
      { name = "AWS_DEFAULT_REGION", value = var.region },
      { name = "HEALTH_FILE", value = "/scratch/heartbeat" },
      { name = "WEBHOOK_URL", value = var.webhook_url },
    ]
    secrets = [
      { name = "SIZES", valueFrom = aws_ssm_parameter.sizes.arn },
      { name = "WEBHOOK_TOKEN", valueFrom = aws_ssm_parameter.webhook_token.arn },
    ]
    mountPoints = [{ sourceVolume = "scratch", containerPath = "/scratch", readOnly = false }]
    healthCheck = {
      command     = ["CMD-SHELL", "python -m app.health"]
      interval    = 30
      timeout     = 5
      retries     = 3
      startPeriod = 45
    }
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        "awslogs-group"         = aws_cloudwatch_log_group.worker.name
        "awslogs-region"        = var.region
        "awslogs-stream-prefix" = "worker"
      }
    }
  }])
}

# Alarm used as an extra deployment-rollback trigger (error spike while a deploy is in progress).
resource "aws_cloudwatch_metric_alarm" "deploy_errors" {
  alarm_name          = "${local.name}-deploy-error-spike"
  alarm_description   = "Worker ProcessingErrors spiking; ECS rolls the deployment back if this fires mid-deploy"
  namespace           = "PixelPipe"
  metric_name         = "ProcessingErrors"
  dimensions          = { Environment = var.environment }
  statistic           = "Sum"
  period              = 60
  evaluation_periods  = 2
  threshold           = var.deploy_error_threshold
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
}

resource "aws_ecs_service" "worker" {
  name                               = "${local.name}-worker"
  cluster                            = aws_ecs_cluster.this.id
  task_definition                    = aws_ecs_task_definition.worker.arn
  desired_count                      = 0
  deployment_minimum_healthy_percent = 100
  deployment_maximum_percent         = 200

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  alarms {
    enable      = true
    rollback    = true
    alarm_names = [aws_cloudwatch_metric_alarm.deploy_errors.alarm_name]
  }

  capacity_provider_strategy {
    capacity_provider = "FARGATE"
    base              = var.on_demand_base
    weight            = 1
  }
  capacity_provider_strategy {
    capacity_provider = "FARGATE_SPOT"
    weight            = var.spot_weight
  }

  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [var.worker_sg_id]
    assign_public_ip = false
  }

  # Autoscaling owns the count; CI owns the task-definition revision.
  lifecycle {
    ignore_changes = [desired_count, task_definition]
  }

  depends_on = [aws_ecs_cluster_capacity_providers.this]
}

# ---------------------------------------------------------------- autoscaling on queue depth
resource "aws_appautoscaling_target" "worker" {
  service_namespace  = "ecs"
  scalable_dimension = "ecs:service:DesiredCount"
  resource_id        = "service/${aws_ecs_cluster.this.name}/${aws_ecs_service.worker.name}"
  min_capacity       = var.min_tasks
  max_capacity       = var.max_tasks
}

resource "aws_appautoscaling_policy" "scale_out" {
  name               = "${local.name}-scale-out"
  policy_type        = "StepScaling"
  service_namespace  = aws_appautoscaling_target.worker.service_namespace
  scalable_dimension = aws_appautoscaling_target.worker.scalable_dimension
  resource_id        = aws_appautoscaling_target.worker.resource_id

  step_scaling_policy_configuration {
    adjustment_type         = "ExactCapacity"
    cooldown                = 60
    metric_aggregation_type = "Maximum"

    dynamic "step_adjustment" {
      for_each = local.step_adjustments
      content {
        metric_interval_lower_bound = tostring(step_adjustment.value.lower)
        metric_interval_upper_bound = step_adjustment.value.upper == null ? null : tostring(step_adjustment.value.upper)
        scaling_adjustment          = step_adjustment.value.tasks
      }
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "backlog_high" {
  alarm_name          = "${local.name}-backlog-high"
  alarm_description   = "ApproximateNumberOfMessagesVisible >= ${local.base_step}: scale workers out"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = var.queue_name }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 1
  threshold           = local.base_step
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_appautoscaling_policy.scale_out.arn]
}

resource "aws_appautoscaling_policy" "scale_in" {
  name               = "${local.name}-scale-in"
  policy_type        = "StepScaling"
  service_namespace  = aws_appautoscaling_target.worker.service_namespace
  scalable_dimension = aws_appautoscaling_target.worker.scalable_dimension
  resource_id        = aws_appautoscaling_target.worker.resource_id

  step_scaling_policy_configuration {
    adjustment_type         = "ExactCapacity"
    cooldown                = 300
    metric_aggregation_type = "Maximum"
    step_adjustment {
      metric_interval_upper_bound = "0"
      scaling_adjustment          = 0 # clamped to min_tasks by Application Auto Scaling
    }
  }
}

# Scale in only when nothing is waiting AND nothing is being processed.
resource "aws_cloudwatch_metric_alarm" "backlog_empty" {
  alarm_name          = "${local.name}-backlog-empty"
  alarm_description   = "Queue (visible + in flight) empty for ${var.scale_in_minutes} minutes: scale workers in"
  comparison_operator = "LessThanOrEqualToThreshold"
  threshold           = 0
  evaluation_periods  = var.scale_in_minutes
  datapoints_to_alarm = var.scale_in_minutes
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_appautoscaling_policy.scale_in.arn]

  metric_query {
    id          = "backlog"
    expression  = "visible + inflight"
    label       = "Visible + in-flight messages"
    return_data = true
  }
  metric_query {
    id = "visible"
    metric {
      namespace   = "AWS/SQS"
      metric_name = "ApproximateNumberOfMessagesVisible"
      dimensions  = { QueueName = var.queue_name }
      period      = 60
      stat        = "Maximum"
    }
  }
  metric_query {
    id = "inflight"
    metric {
      namespace   = "AWS/SQS"
      metric_name = "ApproximateNumberOfMessagesNotVisible"
      dimensions  = { QueueName = var.queue_name }
      period      = 60
      stat        = "Maximum"
    }
  }
}

output "cluster_name" { value = aws_ecs_cluster.this.name }
output "service_name" { value = aws_ecs_service.worker.name }
output "log_group_name" { value = aws_cloudwatch_log_group.worker.name }
output "task_role_arn" { value = aws_iam_role.task.arn }
output "task_exec_role_arn" { value = aws_iam_role.exec.arn }
output "max_tasks" { value = var.max_tasks }
