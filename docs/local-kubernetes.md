# Run CloudVault on local Kubernetes (kind)

This runs the Helm chart on a throwaway [kind](https://kind.sigs.k8s.io/) cluster on your laptop.
It uses local storage and dev auth, so nothing touches AWS and nothing costs money.

Needs: Docker Desktop (running), `kind`, `kubectl` and `helm`.

```bash
kind version && kubectl version --client && helm version
```

## 1. Create the cluster

```bash
kind create cluster --name cloudvault
kubectl cluster-info --context kind-cloudvault
```

## 2. Build the images and load them into kind

kind nodes cannot see images on your laptop until you load them.

```bash
docker build -t cloudvault-backend:local app/backend
docker build -t cloudvault-frontend:local app/frontend
kind load docker-image cloudvault-backend:local cloudvault-frontend:local --name cloudvault
```

## 3. Install the chart

`values-kind.yaml` uses the `:local` images (`pullPolicy: Never`), turns off the Ingress,
persistence and autoscaling, and points the web page at `http://localhost:8000`.

```bash
helm lint k8s/helm/cloudvault -f k8s/helm/cloudvault/values-kind.yaml
helm upgrade --install cloudvault k8s/helm/cloudvault \
  -f k8s/helm/cloudvault/values-kind.yaml --wait --timeout 3m
kubectl get pods,svc
```

Both pods should be `Running` and `READY 1/1`. The readiness probe calls `/api/health`.

## 4. Open the app

Use two terminals:

```bash
kubectl port-forward svc/cloudvault-backend 8000:8000
kubectl port-forward svc/cloudvault-frontend 3000:80
```

- Web page: http://localhost:3000
- API health: http://localhost:8000/api/health
- API docs: http://localhost:8000/docs

Run the chart's built-in check (a pod that calls `/api/health` inside the cluster):

```bash
helm test cloudvault
```

## 5. Things to try (interview practice)

```bash
# Self-healing: delete the pod and watch the Deployment replace it
kubectl delete pod -l app.kubernetes.io/component=backend
kubectl get pods -w

# Config change: the checksum annotation rolls the pods automatically
helm upgrade cloudvault k8s/helm/cloudvault -f k8s/helm/cloudvault/values-kind.yaml \
  --set backend.config.LINK_TTL_HOURS=48
kubectl rollout status deployment/cloudvault-backend

# Inspect what Helm generated
helm get manifest cloudvault | less
```

The HPA is off on kind: it needs shared storage (`STORAGE_BACKEND=aws`) and metrics-server.
To see it render: `helm template cloudvault k8s/helm/cloudvault -f k8s/helm/cloudvault/ci/aws-values.yaml`.

## 6. Clean up

```bash
helm uninstall cloudvault
kind delete cluster --name cloudvault
```

The same steps are in the Makefile: `make kind-up`, `make kind-deploy`, `make kind-down`.

## Differences on k3s (EC2, AWS phase)

- k3s ships Traefik, so `ingress.enabled: true` with `className: traefik` (the chart default)
  serves the page on `/` and the API on `/api` from one address.
- Images come from Amazon ECR; the EC2 instance role is allowed to pull them.
- Use `STORAGE_BACKEND=aws` and `AUTH_MODE=cognito` (see `ci/aws-values.yaml`). Never expose
  dev auth on a public address.
