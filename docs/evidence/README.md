# Evidence checklist

Save one screenshot or recording per line (name files by rubric row, e.g. `04-rollback-ecs-events.png`).

| Row | Evidence |
|---|---|
| 1 Architecture | `docs/architecture.png` (draw.io export), well-architected.md, ADRs |
| 2 AWS services | `make smoke` PASS output; DynamoDB item; thumbnails in S3 |
| 3 IaC | recording: apply -> smoke -> destroy -> empty; dev vs prod tfvars diff |
| 4 CI/CD | green run; Trivy/Checkov results; **broken image auto-rolled back** (ECS events); manual rollback run |
| 5 Security | OIDC role trust policy; IAM policy JSON; KMS key; PR blocked by Checkov |
| 6 Monitoring | dashboard during load; DLQ alarm email; chaos run; health-check replacement |
| 7 Cost | Pricing Calculator link; tag screenshot; budget; empty Tag Editor after destroy |
| 8 Docs/VCS | README, PR history, v1.0.0 tag, commit graph |
| 9 Demo | recorded dry-run, `scaling-report.png` |
