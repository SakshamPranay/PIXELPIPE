#!/usr/bin/env bash
# Roll the worker image out to one environment, with automatic rollback on failure.
#   deploy_ecs.sh <env> <image-ref>        e.g.  deploy_ecs.sh dev 123.dkr.ecr.../pixelpipe-worker@sha256:...
# Steps: clone the current task definition with the new image -> register -> update service ->
# wait for stability (ECS circuit breaker rolls back by itself if tasks keep failing).
# Exit code 0 only if the service is stable on the new revision.
set -euo pipefail
ENV="$1"; IMAGE="$2"
CLUSTER="pixelpipe-${ENV}"; SERVICE="pixelpipe-${ENV}-worker"

PREVIOUS=$(aws ecs describe-services --cluster "$CLUSTER" --services "$SERVICE" \
  --query 'services[0].taskDefinition' --output text)
echo "current task definition: $PREVIOUS"
[ -n "${GITHUB_OUTPUT:-}" ] && echo "previous=$PREVIOUS" >> "$GITHUB_OUTPUT"

# Base the new revision on the LATEST revision of the family (picks up Terraform changes),
# not on what the service currently runs (that is only used for rollback).
aws ecs describe-task-definition --task-definition "pixelpipe-${ENV}-worker" --query taskDefinition \
 | jq --arg IMG "$IMAGE" '
     .containerDefinitions[0].image = $IMG
     | del(.taskDefinitionArn,.revision,.status,.requiresAttributes,.compatibilities,.registeredAt,.registeredBy)' \
 > /tmp/taskdef.json
NEW=$(aws ecs register-task-definition --cli-input-json file:///tmp/taskdef.json \
  --query 'taskDefinition.taskDefinitionArn' --output text)
echo "registered: $NEW"

aws ecs update-service --cluster "$CLUSTER" --service "$SERVICE" --task-definition "$NEW" >/dev/null
if aws ecs wait services-stable --cluster "$CLUSTER" --services "$SERVICE"; then
  ACTIVE=$(aws ecs describe-services --cluster "$CLUSTER" --services "$SERVICE" \
    --query 'services[0].taskDefinition' --output text)
  if [ "$ACTIVE" = "$NEW" ]; then echo "deployed $NEW"; exit 0; fi
  echo "service is stable but on $ACTIVE (ECS rolled back); failing the deploy"
else
  echo "service did not stabilise"
fi
echo "rolling back to $PREVIOUS"
aws ecs update-service --cluster "$CLUSTER" --service "$SERVICE" --task-definition "$PREVIOUS" >/dev/null
exit 1
