# ADR 0002: ECS Fargate workers (not Lambda)
**Status:** accepted

**Context:** The brief asks for a containerised worker that scales on queue depth.

**Decision:** Long-polling Python worker in a container on ECS Fargate.

**Consequences:** Handles CPU-heavy or large images with no 15-minute limit, custom libraries, and graceful SIGTERM handling. Lambda would be simpler for small images and spiky load; we accept more infrastructure to match the brief and keep full control over concurrency and cost.
