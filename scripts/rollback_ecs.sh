#!/usr/bin/env bash
# Point the service back at a known-good task definition (ARN or family:revision).
#   rollback_ecs.sh <env> <task-definition>
set -euo pipefail
ENV="$1"; TASKDEF="$2"
CLUSTER="pixelpipe-${ENV}"; SERVICE="pixelpipe-${ENV}-worker"
aws ecs update-service --cluster "$CLUSTER" --service "$SERVICE" --task-definition "$TASKDEF" >/dev/null
aws ecs wait services-stable --cluster "$CLUSTER" --services "$SERVICE"
echo "rolled back $SERVICE to $TASKDEF"
