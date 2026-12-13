# Cost estimate

Unit prices below come from the **AWS Price List API** (region ap-southeast-1 Singapore, on-demand, queried
2026-12-13). Scenario totals are arithmetic on those prices with the stated assumptions. For the formal estimate,
enter the line items in the [AWS Pricing Calculator](https://calculator.aws/) and paste the share link here:
`TODO: paste Pricing Calculator share link`.

## Unit prices
| Item | Price |
|---|---|
| Fargate vCPU | $0.05056 per vCPU-hour |
| Fargate memory | $0.00553 per GB-hour |
| Fargate Spot | up to about 70% below on-demand; the price varies, so all figures below are the on-demand upper bound |
| Interface VPC endpoint | $0.013 per endpoint per AZ per hour (+ $0.01/GB processed) |
| Gateway endpoints (S3, DynamoDB) | free |
| NAT gateway | $0.059 per hour (+ data processing) |
| SQS standard | $0.40 per million requests |
| DynamoDB on-demand | $0.71 per million write request units |
| KMS customer-managed key | $1 per month + request charges |

Worker task: dev 0.5 vCPU / 1 GB = **$0.0308/hour**; prod 1 vCPU / 2 GB = **$0.0616/hour**.

## Scenarios
| Scenario | Assumptions | Estimate |
|---|---|---|
| **Demo day (dev)** | environment up about 4 hours, endpoints always on while up, two bursts of about 1000 images, ECS at 0 when idle | endpoints 4 h x $0.13 = **$0.52**; Fargate about 90 task-minutes = **$0.05**; KMS key about **$1** (one month minimum, pro-rated by the console, the key is deleted after 7 days); CloudWatch, SQS, S3, DynamoDB: cents. **About $1.5 to $2 for the whole project demo**, and **$0 once destroyed** |
| **Prod-like, 10,000 images/day** | 3 s of 0.5 vCPU per image (measured: 1000 images of 12 MP drained in about 6 min on up to 10 tasks), ECS scales to zero | burst compute 8.3 task-hours/day x $0.0308 = $0.26/day = **about $7.7/month** on-demand (less with Spot) |
| Prod with 1 warm worker | min_tasks = 1, 1 vCPU / 2 GB, 24 x 30 hours | **$44.4/month** |
| Always-on interface endpoints | 5 endpoints x 2 AZ x 730 h x $0.013 | **$94.9/month** |
| Same with one NAT gateway instead | 730 h x $0.059 | **$43.1/month** + data processing |

**What this tells us:** the compute is cheap because it scales to zero; for an always-on environment the five
interface endpoints cost more than a NAT gateway. We chose endpoints for the security posture (no internet path for
workers) and run environments only while in use; for a long-running production the `egress_mode = "nat"` switch
halves that line. See ADR 0004. The cheapest compliant option is to keep gateway endpoints and run interface
endpoints in one AZ for non-production.

## Pricing Calculator line items to enter
1. AWS Fargate, Linux/x86, 0.5 vCPU, 1 GB, about 8.3 task-hours/day (dev-size burst).
2. Amazon SQS standard, 300,000 requests/month (10,000 images x about 30 requests including polling).
3. Amazon S3 standard, 50 GB, 300,000 PUT requests/month; SSE-KMS.
4. Amazon DynamoDB on-demand, 300,000 writes/month, 1 GB storage, PITR on.
5. VPC endpoints: 5 interface endpoints, 2 AZs (and a NAT gateway as the alternative).
6. AWS KMS, 1 customer-managed key. CloudWatch: 1 dashboard, 6 alarms, a few custom metrics.

## Web front end (dev only)
API Gateway HTTP API, one Lambda (256 MB, a few hundred ms per call) and two log groups: **cents per month** at demo
volume (HTTP API is about $1 per million requests; Lambda has a free tier). The status panel polls every
3 s, so leave the page closed when not demoing. CloudFront, WAF and a custom domain are not used.

## Hygiene
- Tags on everything through the provider `default_tags`: Project, Environment, Owner, CostCenter, ManagedBy.
- AWS Budget alert at USD 5 per month (`infra/shared`), email alerts to the owner. Activate the `Project`
  cost-allocation tag in Billing so the tag filter works.
- Levers used: scale to zero, Spot, on-demand DynamoDB, S3 lifecycle (raw uploads expire after 30 days in dev),
  ECR keeps 10 images, log retention 7 days (dev), free gateway endpoints, and `terraform destroy` after use.
- After the demo: `make down` for each environment, then screenshot Tag Editor filtered by `Project=pixelpipe`.
  Only the shared resources (state bucket, ECR repository, OIDC roles, budget) remain.
