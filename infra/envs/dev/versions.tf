terraform {
  required_version = ">= 1.11"

  required_providers {
    aws     = { source = "hashicorp/aws", version = ">= 5.90, < 7.0" }
    random  = { source = "hashicorp/random", version = "~> 3.6" }
    archive = { source = "hashicorp/archive", version = "~> 2.7" }
  }

  # Bucket and key are supplied at init time (see Makefile / README):
  #   terraform init -backend-config="bucket=..." -backend-config="key=envs/<env>.tfstate"
  # S3-native state locking (no DynamoDB lock table needed).
  backend "s3" {
    use_lockfile = true
    encrypt      = true
  }
}
