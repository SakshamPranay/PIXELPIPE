# Run from Git Bash / WSL / macOS / Linux. Needs: terraform >= 1.11, aws CLI (logged in), python 3.12+, docker.
REGION       ?= ap-southeast-1
ENV          ?= dev
ALERT_EMAIL  ?=
IMAGE_TAG    ?= bootstrap
COUNT        ?= 1000
ACCOUNT       = $(shell aws sts get-caller-identity --query Account --output text)
STATE_BUCKET  = pixelpipe-tfstate-$(ACCOUNT)
REGISTRY      = $(ACCOUNT).dkr.ecr.$(REGION).amazonaws.com
TF_BACKEND    = -backend-config="bucket=$(STATE_BUCKET)" -backend-config="region=$(REGION)"

.PHONY: help bootstrap shared up down smoke load poison chaos test lint push web-url web-test

help:
	@echo "bootstrap  one-time: create the Terraform state bucket"
	@echo "shared     one-time: ECR, GitHub OIDC roles, budget      (ALERT_EMAIL=you@x.com)"
	@echo "up         apply an environment                          (ENV=dev|prod ALERT_EMAIL=...)"
	@echo "push       build+push an image                           (TAG=<unique tag>)"
	@echo "smoke      1 image end to end                            (ENV=dev)"
	@echo "web-url    print the web UI address and access code     (ENV=dev)"
	@echo "web-test   end-to-end test of the web UI over HTTPS     (ENV=dev)"
	@echo "load       burst + scaling-report.png                    (ENV=dev COUNT=1000)"
	@echo "poison     corrupt image -> DLQ -> alarm email"
	@echo "chaos      stop 2 workers mid-load"
	@echo "down       destroy an environment                        (ENV=dev)"

bootstrap:
	cd infra/bootstrap && terraform init && terraform apply

shared:
	cd infra/shared && terraform init -reconfigure $(TF_BACKEND) -backend-config="key=shared.tfstate" \
	  && terraform apply -var="alert_email=$(ALERT_EMAIL)"

up:
	cd infra/envs/$(ENV) && terraform init -reconfigure $(TF_BACKEND) -backend-config="key=envs/$(ENV).tfstate" \
	  && terraform apply -var="alert_email=$(ALERT_EMAIL)" -var="image_tag=$(IMAGE_TAG)"

down:
	cd infra/envs/$(ENV) && terraform init -reconfigure $(TF_BACKEND) -backend-config="key=envs/$(ENV).tfstate" \
	  && terraform destroy -var="alert_email=$(ALERT_EMAIL)" -var="image_tag=$(IMAGE_TAG)"

push:
	@test -n "$(TAG)" || (echo "usage: make push TAG=v0.1.0" && exit 1)
	aws ecr get-login-password --region $(REGION) | docker login --username AWS --password-stdin $(REGISTRY)
	docker build -t $(REGISTRY)/pixelpipe-worker:$(TAG) worker
	docker push $(REGISTRY)/pixelpipe-worker:$(TAG)

smoke:
	python scripts/smoke.py --env $(ENV) --region $(REGION)

web-url:
	@cd infra/envs/$(ENV) && echo "URL : $$(terraform output -raw frontend_url)" && echo "CODE: $$(terraform output -raw frontend_demo_code)"

web-test:
	@cd infra/envs/$(ENV) && python ../../../scripts/web_e2e.py --url "$$(terraform output -raw frontend_url)" --code "$$(terraform output -raw frontend_demo_code)"

load:
	python scripts/loadtest.py --env $(ENV) --region $(REGION) --count $(COUNT)

poison:
	python scripts/poison.py --env $(ENV) --region $(REGION)

chaos:
	./scripts/chaos.sh $(ENV) 2

lint:
	cd worker && ruff check . && terraform fmt -check -recursive ../infra

test:
	cd worker && python -m pytest -q
