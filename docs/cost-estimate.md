# Cost estimate

> Figures below are rough, region ap-southeast-1, and **must be confirmed in the AWS Pricing
> Calculator**; paste the share link here: `TODO: add calculator link`.

## Where the money goes
| Item | Cost driver | Lever used |
|---|---|---|
| Fargate workers | vCPU-hours and GB-hours while running | Scale to zero when idle; Spot for non-base tasks |
| Interface VPC endpoints (5) | per endpoint, per AZ, per hour (about 10 endpoint-AZs per environment) | Run the environment only during work sessions; `egress_mode = "nat"` is the alternative (see ADR 0004) |
| S3, SQS, DynamoDB | per request and GB; negligible at demo scale | On-demand DynamoDB, lifecycle expiry |
| KMS | per key per month plus requests | One shared key, S3 bucket keys |
| CloudWatch | logs ingestion, custom metrics, dashboard | 7-day retention in dev |

## Scenarios to enter in the Calculator
1. **Demo (dev):** 2 hours/day of 1-10 tasks, 5 interface endpoints x 2 AZs, 1000 images per run.
2. **Prod-like:** 10,000 images/day, about 1.5 s of 0.5 vCPU / 1 GB per image, 1 warm task.

## Hygiene
- Tags on everything via provider `default_tags`: Project, Environment, Owner, CostCenter, ManagedBy.
- AWS Budget alert at USD 5 (`infra/shared`, set `alert_email`). Activate the `Project` cost-allocation tag in Billing for the tag filter to work.
- After the demo: `make down` for each environment, then screenshot Tag Editor filtered by `Project=pixelpipe` showing no resources.
