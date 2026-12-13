# Architecture and data flow

The upload path never waits on image processing: S3 hands every new object to SQS, and
workers in two AZs drain the queue at whatever rate the backlog needs.

```mermaid
flowchart LR
  user([Browser]) -- "page + API (HTTPS)" --> api[API Gateway + Lambda<br/>serves UI, signs uploads]
  api -. "presigned POST" .-> up
  user -- "1 upload (direct to S3)" --> up[(S3 uploads<br/>SSE-KMS)]
  up -- "2 ObjectCreated" --> q[[SQS jobs queue<br/>long polling, SSE-KMS]]
  q -. "maxReceiveCount=3" .-> dlq[[SQS DLQ]]
  subgraph vpc["VPC 10.20.0.0/16 (2 AZs)"]
    subgraph priv["Private subnets (AZ a + AZ b)"]
      w["ECS Fargate workers<br/>(Spot + 1 on-demand base)"]
    end
    ep["VPC endpoints<br/>S3 + DynamoDB (gateway)<br/>ECR, Logs, SQS, SSM (interface)"]
  end
  q -- "3 long poll" --> w
  w -- "4 3 EXIF-stripped WebP sizes" --> th[(S3 thumbnails<br/>SSE-KMS)]
  w -- "5 conditional PutItem, then delete msg" --> ddb[(DynamoDB<br/>on-demand + PITR)]
  w --> ep
  cw{{"CloudWatch alarm on<br/>ApproximateNumberOfMessagesVisible"}} -- "6 step scaling 0..10 tasks" --> w
  q --> cw
  dlq -- "alarm" --> sns[SNS email]
  w -- "logs + EMF metrics" --> cwl[CloudWatch Logs + dashboard]
  gh[GitHub Actions<br/>OIDC, no keys] -- "push image (SHA tag)" --> ecr[ECR]
  gh -- "register task def, rolling deploy" --> w
  ecr -. pull .-> w
```

| # | Step |
|---|------|
| 1 | A user uploads a photo to the uploads bucket. |
| 2 | S3 sends an `ObjectCreated` event to SQS (suffix filter `.jpg .jpeg .png .webp`, upper and lower case). |
| 3 | Worker tasks long-poll the queue from private subnets through VPC endpoints. |
| 4 | They write 3 resized, EXIF-stripped WebP variants (150, 400, 800 px) to the thumbnails bucket. |
| 5 | They record metadata in DynamoDB with a conditional write, then delete the message. |
| 6 | A CloudWatch alarm on `ApproximateNumberOfMessagesVisible` drives Application Auto Scaling (0..10 tasks). Messages that fail 3 times go to the DLQ, which raises an SNS email. |

> Export this to draw.io with the official AWS icons for `docs/architecture.png`, keeping
> the same numbering (see `docs/evidence/README.md`).
