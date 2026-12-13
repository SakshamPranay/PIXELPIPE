# Runbook

## DLQ alarm fired (`pixelpipe-<env>-dlq-not-empty`)
1. Look at the failing messages: SQS console > `pixelpipe-<env>-jobs-dlq` > Poll for messages. The body names the S3 key.
2. Check the worker error in CloudWatch Logs Insights:
   `fields @timestamp, error, error_type, message_id | filter level = "ERROR" | sort @timestamp desc`
3. Corrupt or unsupported image (`InvalidImageError`): expected. Delete the message, tell the uploader.
4. Bug or outage (many errors, valid images): fix and deploy, then **redrive**: SQS console > DLQ > "Start DLQ redrive" > back to source queue.

## Backlog not draining (`oldest-message-age` alarm)
- Dashboard: are tasks running? Desired vs running. At `max_tasks`: raise it in tfvars.
- Tasks stuck starting: ECS service events (image pull, secrets, endpoint problems).
- Scale-out from zero takes 1-3 min (1-minute SQS metrics + alarm evaluation + Fargate start): normal.

## Bad deployment
- The circuit breaker rolls back automatically. To force: run the **Manual rollback** workflow with a known-good image reference.
- CLI: `scripts/rollback_ecs.sh <env> <previous-task-definition-arn>`.

## Tear down
`make down ENV=dev` (and `prod`). Then check Resource Groups / Tag Editor for `Project=pixelpipe`.
