provider "aws" {
  region = var.region
  default_tags {
    tags = {
      Project     = var.project
      Environment = var.environment
      Owner       = var.owner
      CostCenter  = var.cost_center
      ManagedBy   = "terraform"
    }
  }
}

locals {
  name = "${var.project}-${var.environment}"
}

# Created once by infra/shared; one repo serves dev and prod ("build once, deploy many").
data "aws_ecr_repository" "worker" {
  name = "${var.project}-worker"
}

module "network" {
  source      = "../../modules/network"
  name        = local.name
  region      = var.region
  egress_mode = var.egress_mode
}

module "storage" {
  source              = "../../modules/storage"
  project             = var.project
  environment         = var.environment
  region              = var.region
  force_destroy       = var.force_destroy
  uploads_expiry_days = var.uploads_expiry_days
}

module "queue" {
  source             = "../../modules/queue"
  name               = local.name
  kms_key_arn        = module.storage.kms_key_arn
  uploads_bucket_id  = module.storage.uploads_bucket_id
  uploads_bucket_arn = module.storage.uploads_bucket_arn
}

module "data" {
  source              = "../../modules/data"
  name                = local.name
  kms_key_arn         = module.storage.kms_key_arn
  deletion_protection = !var.force_destroy
}

module "compute" {
  source             = "../../modules/compute"
  project            = var.project
  environment        = var.environment
  region             = var.region
  private_subnet_ids = module.network.private_subnet_ids
  worker_sg_id       = module.network.worker_sg_id
  ecr_repository_url = data.aws_ecr_repository.worker.repository_url
  ecr_repository_arn = data.aws_ecr_repository.worker.arn
  kms_key_arn        = module.storage.kms_key_arn
  queue_url          = module.queue.queue_url
  queue_arn          = module.queue.queue_arn
  queue_name         = module.queue.queue_name
  uploads_bucket_id  = module.storage.uploads_bucket_id
  uploads_bucket_arn = module.storage.uploads_bucket_arn
  thumbs_bucket_id   = module.storage.thumbs_bucket_id
  thumbs_bucket_arn  = module.storage.thumbs_bucket_arn
  table_name         = module.data.table_name
  table_arn          = module.data.table_arn
  image_tag          = var.image_tag
  cpu                = var.cpu
  memory             = var.memory
  min_tasks          = var.min_tasks
  max_tasks          = var.max_tasks
  scaling_steps      = var.scaling_steps
  scale_in_minutes   = var.scale_in_minutes
  on_demand_base     = var.on_demand_base
  spot_weight        = var.spot_weight
  log_retention_days = var.log_retention_days
  thumbnail_sizes    = var.thumbnail_sizes
}

module "frontend" {
  count              = var.enable_frontend ? 1 : 0
  source             = "../../modules/frontend"
  project            = var.project
  environment        = var.environment
  region             = var.region
  kms_key_arn        = module.storage.kms_key_arn
  uploads_bucket_id  = module.storage.uploads_bucket_id
  uploads_bucket_arn = module.storage.uploads_bucket_arn
  thumbs_bucket_id   = module.storage.thumbs_bucket_id
  thumbs_bucket_arn  = module.storage.thumbs_bucket_arn
  queue_url          = module.queue.queue_url
  queue_arn          = module.queue.queue_arn
  dlq_url            = module.queue.dlq_url
  dlq_arn            = module.queue.dlq_arn
  cluster_name       = module.compute.cluster_name
  service_name       = module.compute.service_name
  table_name         = module.data.table_name
  table_arn          = module.data.table_arn
  force_destroy      = var.force_destroy
  log_retention_days = var.log_retention_days
}

module "observability" {
  source       = "../../modules/observability"
  project      = var.project
  environment  = var.environment
  region       = var.region
  kms_key_arn  = module.storage.kms_key_arn
  queue_name   = module.queue.queue_name
  dlq_name     = module.queue.dlq_name
  cluster_name = module.compute.cluster_name
  service_name = module.compute.service_name
  max_tasks    = module.compute.max_tasks
  alert_email  = var.alert_email
}
