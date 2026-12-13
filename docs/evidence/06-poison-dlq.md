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

Note: no SNS email subscription was configured for this run, so no email was sent; the alarm state above is the evidence. Redrive steps: docs/runbook.md.
