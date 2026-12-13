output "uploads_bucket" { value = module.storage.uploads_bucket_id }
output "thumbs_bucket" { value = module.storage.thumbs_bucket_id }
output "queue_url" { value = module.queue.queue_url }
output "table_name" { value = module.data.table_name }
output "cluster_name" { value = module.compute.cluster_name }
output "service_name" { value = module.compute.service_name }
output "dashboard_name" { value = module.observability.dashboard_name }
output "sns_topic_arn" { value = module.observability.sns_topic_arn }
output "frontend_url" { value = try(module.frontend[0].url, null) }
output "frontend_demo_code" {
  value     = try(module.frontend[0].demo_code, null)
  sensitive = true
}
