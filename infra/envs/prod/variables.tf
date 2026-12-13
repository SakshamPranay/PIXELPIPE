variable "region" {
  type    = string
  default = "ap-southeast-1"
}

variable "project" {
  type    = string
  default = "pixelpipe"
}

variable "environment" { type = string }

variable "owner" {
  type    = string
  default = "saksham"
}

variable "cost_center" {
  type    = string
  default = "college-uc15"
}

variable "alert_email" {
  type    = string
  default = ""
}

variable "egress_mode" {
  type    = string
  default = "endpoints"
}

variable "cpu" { type = number }
variable "memory" { type = number }
variable "min_tasks" { type = number }
variable "max_tasks" { type = number }

variable "scaling_steps" {
  type = list(object({ threshold = number, tasks = number }))
}

variable "scale_in_minutes" {
  type    = number
  default = 5
}

variable "on_demand_base" {
  type    = number
  default = 1
}

variable "spot_weight" {
  type    = number
  default = 3
}

variable "log_retention_days" { type = number }
variable "uploads_expiry_days" { type = number }
variable "force_destroy" { type = bool }

variable "thumbnail_sizes" {
  type    = string
  default = "150,400,800"
}

variable "enable_frontend" {
  description = "Deploy the web front end (CloudFront + API Gateway + Lambda)"
  type        = bool
  default     = false
}

variable "image_tag" {
  type    = string
  default = "bootstrap"
}
