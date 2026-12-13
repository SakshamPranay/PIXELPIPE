# ADR 0004: Private subnets with VPC endpoints (NAT as a switch)
**Status:** accepted

**Decision:** Workers have no public IP and no internet route. Free gateway endpoints for S3 and DynamoDB; interface endpoints for ECR (api, dkr), CloudWatch Logs, SQS and SSM (task-definition secrets). `egress_mode = "nat"` swaps the interface endpoints for one NAT gateway.

**Consequences:** Traffic never leaves the AWS network and the security group can allow only 443 to the endpoints and the S3/DynamoDB prefix lists. Interface endpoints are billed per AZ-hour, so environments run only while in use. A NAT is simpler but gives workers a path to the internet.

**Cost note (Singapore prices, see docs/cost-estimate.md):** 5 interface endpoints x 2 AZs = $0.13/hour, about $95/month if always on, versus about $43/month for one NAT gateway. We accept this for the security posture and run non-production environments only while in use; a long-running production can switch to `egress_mode = "nat"` or keep interface endpoints in a single AZ.
