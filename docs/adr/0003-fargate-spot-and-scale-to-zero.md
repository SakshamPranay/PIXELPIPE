# ADR 0003: Fargate Spot, scale to zero, exact-capacity step scaling
**Status:** accepted

**Decision:** 1 on-demand base task, remaining tasks weighted 3:1 to Spot. Step scaling on `ApproximateNumberOfMessagesVisible` sets an exact task count (1 / 3 / 6 / 10). Scale in to `min_tasks` (0 in dev) only after visible + in-flight messages are 0 for 5 minutes.

**Consequences:** Up to about 70% cheaper compute. A Spot interruption sends SIGTERM (2 minutes notice); the worker finishes its image and hands back the rest, and any unfinished message reappears after the visibility timeout. Scale-out from zero takes 1-3 minutes because SQS metrics are 1-minute. Scaling in on visible alone would kill busy workers, hence the in-flight term. With zero tasks, "service stable" proves nothing, so deployments are gated by a smoke test, and prod keeps `min_tasks = 1`.
