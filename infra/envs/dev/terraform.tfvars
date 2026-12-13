# DEV: cheap and disposable
environment         = "dev"
cpu                 = 512
memory              = 1024
min_tasks           = 0 # scale to zero when idle
max_tasks           = 10
log_retention_days  = 7
uploads_expiry_days = 30
force_destroy       = true # lets `terraform destroy` empty the buckets
enable_frontend     = true # web UI: CloudFront + API Gateway + Lambda
scaling_steps = [
  { threshold = 1, tasks = 1 },
  { threshold = 50, tasks = 3 },
  { threshold = 200, tasks = 6 },
  { threshold = 500, tasks = 10 },
]
# alert_email = "you@example.com"   # set this (or pass -var) to receive alarm emails
