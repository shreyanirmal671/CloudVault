# CloudVault developer commands. Needs GNU make (Linux, macOS, WSL, or Git Bash with make).
.PHONY: help dev down test lint format build build-lambda frontend-check helm-lint kind-up kind-deploy kind-down

BACKEND  := app/backend
FRONTEND := app/frontend
CHART    := k8s/helm/cloudvault
KIND_CLUSTER := cloudvault

help: ## Show this help
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  %-16s %s\n", $$1, $$2}'

dev: ## Run the app locally with docker compose (web :3000, API :8000)
	docker compose up --build

down: ## Stop the local stack (add -v to docker compose down to wipe data)
	docker compose down

test: ## Backend tests with coverage
	cd $(BACKEND) && python -m pytest

lint: ## Lint backend (ruff) and frontend (eslint + tsc)
	cd $(BACKEND) && ruff check . && ruff format --check .
	cd $(FRONTEND) && npm run lint && npm run typecheck

format: ## Format backend code
	cd $(BACKEND) && ruff format . && ruff check --fix .

frontend-check: ## Frontend lint, typecheck and build
	cd $(FRONTEND) && npm ci && npm run lint && npm run typecheck && npm run build

build: ## Build all three Docker images
	docker build -t cloudvault-backend:local $(BACKEND)
	docker build -t cloudvault-backend-lambda:local -f $(BACKEND)/Dockerfile.lambda $(BACKEND)
	docker build -t cloudvault-frontend:local $(FRONTEND)

helm-lint: ## Lint and render the Helm chart
	helm lint $(CHART)
	helm lint $(CHART) -f $(CHART)/values-kind.yaml
	helm template cloudvault $(CHART) -f $(CHART)/values-kind.yaml > /dev/null

kind-up: ## Create a local kind cluster
	kind get clusters | grep -qx $(KIND_CLUSTER) || kind create cluster --name $(KIND_CLUSTER)

kind-deploy: build ## Load the images into kind and install the chart
	kind load docker-image cloudvault-backend:local cloudvault-frontend:local --name $(KIND_CLUSTER)
	helm upgrade --install cloudvault $(CHART) -f $(CHART)/values-kind.yaml --wait --timeout 3m
	@echo "Now run: kubectl port-forward svc/cloudvault-backend 8000:8000  and  kubectl port-forward svc/cloudvault-frontend 3000:80"

kind-down: ## Delete the kind cluster
	kind delete cluster --name $(KIND_CLUSTER)
