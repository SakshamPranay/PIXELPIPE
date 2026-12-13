# Deployment rollback (ECS circuit breaker), dev, 2026-12-13

**Scenario:** a bad release. Task-definition revision 6 is revision 5 plus `BROKEN=true`, which makes the
worker exit immediately on start (`worker/app/main.py`). Deployed with
`aws ecs update-service ... --task-definition ...:6 --desired-count 1` (autoscaling min temporarily 1 so the
deployment had a task to judge; restored to 0 afterwards).

| Time (UTC) | Event |
|---|---|
| 13:06:38 | Revision 6 deployed (rolling update, min healthy 100%, max 200%, circuit breaker + rollback on) |
| 13:07 - 13:09 | Tasks start and exit with code 1 ("Essential container in task exited"); failed count 1, 2, 3 |
| 13:09:36 | ECS: "deployment failed: tasks failed to start" then "rolling back to deployment ecs-svc/5622009013425497222" |
| 13:10:02 | "has reached a steady state" on **revision 5**; deployment COMPLETED |

Time from bad deploy to automatic recovery: about 3.5 minutes, with no human action.

Service events (ECS console times are IST, UTC+5:30):
```
18:40:02 (service pixelpipe-dev-worker) has reached a steady state.
18:40:02 (service pixelpipe-dev-worker) (deployment ecs-svc/5622009013425497222) deployment completed.
18:39:36 (service pixelpipe-dev-worker) rolling back to deployment ecs-svc/5622009013425497222.
18:39:36 (service pixelpipe-dev-worker) (deployment ecs-svc/0228821070996236648) deployment failed: tasks failed to start.
18:39:12 (service pixelpipe-dev-worker) has started 1 tasks: ...
```

**After the rollback:** `python scripts/smoke.py --env dev` PASS (3 thumbnails + DynamoDB item DONE).

## Why the smoke test is also a gate
With scale-to-zero the service can be "stable" with no tasks, so the circuit breaker alone proves nothing.
`deploy.yml` therefore runs the smoke test after every deploy and rolls back to the previous task definition if it
fails (`scripts/rollback_ecs.sh`). A manual rollback is the `Manual rollback / redeploy` workflow.

## Housekeeping learned from the demo
`scripts/deploy_ecs.sh` clones the **latest** revision of the family, so a hand-registered broken revision must be
deregistered (`aws ecs deregister-task-definition`) or the next CI deploy would copy `BROKEN=true`. Done here.
