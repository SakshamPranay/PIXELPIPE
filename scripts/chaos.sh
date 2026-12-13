#!/usr/bin/env bash
# Stop N running workers mid-load. ECS replaces them; unfinished messages reappear
# on the queue after the visibility timeout, so no image is lost.
#   ./scripts/chaos.sh dev 2
set -euo pipefail
ENV="${1:-dev}"; COUNT="${2:-2}"
CLUSTER="pixelpipe-${ENV}"
SERVICE="pixelpipe-${ENV}-worker"
TASKS=$(aws ecs list-tasks --cluster "$CLUSTER" --service-name "$SERVICE" --query 'taskArns[]' --output text)
[ -n "$TASKS" ] || { echo "no running tasks in $CLUSTER"; exit 1; }
i=0
for t in $TASKS; do
  [ "$i" -ge "$COUNT" ] && break
  echo "stopping $t"
  aws ecs stop-task --cluster "$CLUSTER" --task "$t" --reason "chaos test" >/dev/null
  i=$((i+1))
done
echo "stopped $i task(s); watch ECS replace them and the queue drain."
