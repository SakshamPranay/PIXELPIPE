# ADR 0001: SQS between S3 and the worker (not direct invoke or EventBridge)
**Status:** accepted

**Context:** Uploads are bursty; processing is slower than uploading and can fail.

**Decision:** S3 event notification straight to an SQS standard queue with a DLQ.

**Consequences:** The queue buffers bursts, gives retries and a DLQ, and exposes `ApproximateNumberOfMessagesVisible`, the metric we scale on. Standard (not FIFO) because order is irrelevant; duplicates are handled by idempotent writes. EventBridge would add routing flexibility we do not need and a hop with no backlog metric.
