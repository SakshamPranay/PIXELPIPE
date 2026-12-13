# Reproducibility: destroy and re-apply from empty (dev, 2026-12-13)

No console clicks. Same commit, same `terraform.tfvars`.

| Step | Command | Result | Time |
|---|---|---|---|
| Before | `terraform state list` | 82 state entries (70 resources + data sources); 1815 uploads and 5439 thumbnails in S3 | |
| Destroy | `terraform destroy -var alert_email=... -var image_tag=<sha>` | **70 destroyed** (VPC, endpoints, buckets incl. objects via `force_destroy`, KMS key scheduled for deletion, ECS, queue, table, alarms, dashboard) | **2 min 29 s** |
| Check | `aws ecs list-clusters`, VPC endpoint query | no cluster, no endpoints left (the tagging API lagged for a while; it is eventually consistent) | |
| Re-apply | `terraform apply -var alert_email=... -var image_tag=3707d8a8...` | **70 added** | **1 min 44 s** |
| Verify | `python scripts/smoke.py --env dev` | **PASS**: 3 thumbnails + DynamoDB item DONE, workers scaled up from zero | |

Same resource count destroyed and created (70), so the stack is fully reproducible from code.

## Findings
- A fresh environment needs a real image tag: Terraform's default `bootstrap` tag does not exist in ECR, which is harmless at 0 tasks but fails on the first scale-up. Fix: `IMAGE_TAG=<existing tag>` on `make up`, or run the deploy workflow once.
- A rebuild creates a new SNS subscription; the email must be confirmed again.
- The KMS key from the destroyed stack stays "pending deletion" for 7 days (the minimum); a new key is created on re-apply. `alias/pixelpipe-dev` is recreated.
- Shared resources (state bucket, ECR, OIDC roles, budget) are deliberately not part of an environment destroy.
