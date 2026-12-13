# Load and chaos test (dev, 2026-12-13)

Graph: `scaling-report.png` (data: `scaling-report.csv`), rebuilt from CloudWatch metrics
(`scripts/scaling_report.py`). `chaos-run/` holds the local sampler output of the second burst.

## Burst 1: 1000 images (`scripts/loadtest.py --count 1000`)
| Time (UTC) | Queue visible | Workers |
|---|---|---|
| 12:29 | 1006 | 0 (alarm fires) |
| 12:30 | 1006 | 1 running |
| 12:32 | 466 | 8 running, desired 10 |
| 12:33 | 342 | 10 running (cap) |
| about 12:35 | 0 | queue drained in about 6 minutes |
| about 12:47 | 0 | scaled back to 0 (after 5 empty minutes) |

Result: all 1005 images (1000 copies plus 5 seeds) processed: 1007 DynamoDB items, 3 thumbnails each.

## Burst 2: 800 images plus chaos (`scripts/chaos.sh dev 2`)
- 12:52:45 10 workers running, 745 visible, 5 in flight.
- 12:52:52 two workers stopped (`aws ecs stop-task`, reason "chaos test").
- ECS service events: "has started 2 tasks" twice, then "has reached a steady state"; 10 running again within 2 minutes.
- Queue drained; **no image lost**: DynamoDB 1812 items (1007 + 805), 1810 load-test source objects, 5430 thumbnail objects (1810 x 3).
- The DLQ contains only the deliberate poison image (`06-poison-dlq.md`), nothing from the chaos run.

## Notes for the viva
- Scale-out from zero took about 1 minute to the first task and about 3 minutes to the 10-task cap (1-minute SQS metrics plus alarm evaluation plus Fargate start).
- Scale-in waits for visible + in-flight = 0 for 5 minutes, so it stepped 10 -> 6 -> 0 only after the poison message left the queue.
- One local sampler run died on a transient TLS error on the developer machine; the sampler now retries, and the graph is built from CloudWatch, which recorded everything regardless.
