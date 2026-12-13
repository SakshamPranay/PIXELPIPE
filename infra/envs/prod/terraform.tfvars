# PROD: same modules as dev, different values (environment parity)
environment         = "prod"
cpu                 = 1024
memory              = 2048
min_tasks           = 1 # always one warm worker
max_tasks           = 10
log_retention_days  = 30
uploads_expiry_days = 0 # keep originals
force_destroy       = false
enable_frontend     = false # enable deliberately; the demo UI is not part of a production baseline
scaling_steps = [
  { threshold = 1, tasks = 2 },
  { threshold = 50, tasks = 4 },
  { threshold = 200, tasks = 7 },
  { threshold = 500, tasks = 10 },
]
# alert_email = "you@example.com"
