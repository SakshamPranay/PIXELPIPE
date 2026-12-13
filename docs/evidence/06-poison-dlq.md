# Poison-pill test (corrupt .jpg -> 3 attempts -> DLQ -> alarm)

Run on 2026-12-13 against pixelpipe-dev. Upload: `python scripts/poison.py --env dev`.

## Worker errors (CloudWatch Logs)
```
2026-12-13T12:30:46Z ERROR InvalidImageError ad1fd44a-9f6e-4a90-9e09-9a35feb731e4
2026-12-13T12:33:46Z ERROR InvalidImageError ad1fd44a-9f6e-4a90-9e09-9a35feb731e4
2026-12-13T12:36:46Z ERROR InvalidImageError ad1fd44a-9f6e-4a90-9e09-9a35feb731e4
```
## Queue state
```
pixelpipe-dev-jobs (visible, in-flight): 0	0
pixelpipe-dev-jobs-dlq (visible, in-flight): 1	0
```
## Alarm
```
pixelpipe-dev-dlq-not-empty	ALARM	Threshold Crossed: 1 datapoint [1.0 (13/12/26 12:40:00)] was greater than the threshold (0.0).
```

## Second run, with the SNS email subscription confirmed (13:23-13:38 UTC)
DLQ purged and alarm reset to OK, then a new corrupt `.jpg` uploaded at 13:23:40.

| Time (UTC) | Event |
|---|---|
| 13:26:45, 13:29:45, 13:32:45 | Worker logs `InvalidImageError`, 3 attempts 3 minutes apart (visibility timeout 180 s) |
| about 13:35:45 | Message moved to the DLQ (maxReceiveCount = 3) |
| 13:38:06 | Alarm `pixelpipe-dev-dlq-not-empty` OK -> ALARM ("1 datapoint [1.0] was greater than the threshold (0.0)") |
| 13:38:06 | CloudWatch alarm history: "Successfully executed action arn:aws:sns:ap-southeast-1:...:pixelpipe-dev-alerts" |

Screenshot the alarm email from the inbox and save it here as `06-dlq-alarm-email.png`.
Redrive steps: `docs/runbook.md`.
