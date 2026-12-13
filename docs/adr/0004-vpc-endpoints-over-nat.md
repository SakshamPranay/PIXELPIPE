# ADR 0004: Private subnets with VPC endpoints (NAT as a switch)
**Status:** accepted

**Decision:** Workers have no public IP and no internet route. Free gateway endpoints for S3 and DynamoDB; interface endpoints for ECR (api, dkr), CloudWatch Logs, SQS and SSM (task-definition secrets). `egress_mode = "nat"` swaps the interface endpoints for one NAT gateway.

**Consequences:** Traffic never leaves the AWS network and the security group can allow only 443 to the endpoints and the S3/DynamoDB prefix lists. Interface endpoints are billed per AZ-hour, so environments run only while in use. A NAT is simpler but gives workers a path to the internet.
