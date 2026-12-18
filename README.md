# CloudVault

**A secure file-sharing platform on AWS, deployed two ways: serverless and on Kubernetes, all built with Terraform and shipped through GitHub Actions.**

Users sign up, upload files, create share links that expire automatically, and get an email when someone downloads a file. The app is kept simple on purpose; the cloud architecture is the real project.

> **Status:** 🚧 In progress. The app, Docker setup, Helm chart and CI run locally; nothing is deployed on AWS yet. See the [Roadmap](#roadmap) for what is done and what is next.
>
> **Live demo:** _coming soon_ · **Demo video:** _coming soon_

---

## Architecture

```mermaid
flowchart LR
    U[Users / Browser] --> CF[CloudFront<br/>React site on S3]
    CF --> APIGW[API Gateway<br/>Cognito JWT auth]
    APIGW --> L[Lambda API<br/>FastAPI Docker image]
    L --> S3[(S3<br/>file storage)]
    L --> DDB[(DynamoDB<br/>metadata + expiring links)]
    S3 -- upload event --> EB[EventBridge]
    EB --> W[Worker Lambda<br/>check + tag]
    W --> SNS[SNS<br/>email alerts]
    W -. failures .-> DLQ[SQS dead-letter queue]

    subgraph VPC [Custom VPC 10.0.0.0/16]
        subgraph PUB [Public subnet]
            EC2[EC2 Ubuntu<br/>k3s Kubernetes + Helm]
        end
        subgraph PRIV [Private subnet]
            W
        end
    end

    GHA[GitHub Actions + Terraform<br/>OIDC, no stored AWS keys] -. deploys .-> L
    GHA -. deploys .-> EC2
```

**Track A: serverless.** CloudFront → API Gateway → Lambda → S3 + DynamoDB, with an event pipeline (EventBridge → worker Lambda → SNS).

**Track B: containers.** The same Docker image runs on k3s Kubernetes on an EC2 instance inside a custom VPC, deployed with Helm.

**Security and monitoring (whole account).** CloudTrail, an auto-remediation Lambda, CloudWatch dashboards and alarms, X-Ray tracing, and AWS Budgets.

---

## Tech stack

| Area | Tools |
| --- | --- |
| App | Python, FastAPI, React |
| Containers | Docker, docker-compose, Amazon ECR |
| Serverless | AWS Lambda, API Gateway, EventBridge, SNS, SQS |
| Storage and data | Amazon S3, DynamoDB (TTL) |
| Identity and security | Amazon Cognito, IAM (least privilege), CloudTrail, SSM Session Manager |
| Networking | VPC, public/private subnets, security groups, gateway endpoints, VPC Flow Logs, CloudFront |
| Compute and Kubernetes | EC2 (Ubuntu), k3s, Helm |
| Infrastructure as Code | Terraform (modules, remote state in S3, dev/prod environments) |
| CI/CD | GitHub Actions, OIDC, Checkov |
| Monitoring and cost | CloudWatch, X-Ray, AWS Budgets, cost-allocation tags |

---

## Features

- Sign-up and login with Amazon Cognito
- Direct-to-S3 uploads with presigned URLs (files never pass through Lambda)
- Share links that expire automatically using DynamoDB TTL
- Email notification when a shared file is downloaded
- Event-driven processing of every upload, with a dead-letter queue for failures
- Automatic fixes for risky changes: public S3 buckets are locked again, and 0.0.0.0/0 rules on ports 22/3389 are removed
- Every resource created from code with Terraform; every change deployed by GitHub Actions

---

## Key design decisions

| Decision | Why |
| --- | --- |
| Presigned S3 uploads | Large files go straight to S3: faster, cheaper, and nothing for Lambda to time out on |
| Gateway endpoints instead of a NAT Gateway | Private subnets reach S3 and DynamoDB for free instead of paying for a NAT Gateway every hour |
| GitHub OIDC instead of AWS access keys | No long-lived secrets stored in GitHub; each run gets a short-lived role |
| SSM Session Manager instead of SSH | Port 22 stays closed; access is controlled and logged through IAM |
| Same Docker image on Lambda and k3s | Lets us compare serverless and Kubernetes on cost, scaling and effort |
| Separate dev and prod environments | Changes are tested in dev before a manually approved prod deploy |

More detail in [`docs/decisions.md`](docs/decisions.md).

---

## Repository structure

```
cloudvault/
├── app/
│   ├── backend/                FastAPI API (Python 3.12)
│   │   ├── app/                routes, auth, settings, storage interfaces (local + AWS)
│   │   ├── workers/            upload worker Lambda (S3 event → check → tag)
│   │   ├── security/           auto-remediation Lambda (CloudTrail events)
│   │   ├── tests/              pytest + moto (fake AWS), 80% coverage gate
│   │   ├── Dockerfile          Uvicorn image for docker-compose and Kubernetes
│   │   └── Dockerfile.lambda   Lambda image (API, worker and remediation handlers)
│   └── frontend/               React + Vite + TypeScript page, served by nginx
├── infra/                      Terraform (AWS phase, not written yet)
├── k8s/
│   └── helm/cloudvault/        Helm chart: Deployments, Services, Ingress, ConfigMap, Secret, HPA
├── .github/workflows/ci.yml    lint, tests, frontend build, Docker builds, helm lint
├── docs/                       design decisions, API reference, local Kubernetes guide
├── docker-compose.yml
├── Makefile                    make dev / test / lint / build / kind-up / kind-deploy
└── README.md
```

---

## Run it locally

Everything runs on a laptop for free: files are stored on disk, metadata in SQLite, and login
is a simple dev mode (pick any user name). No AWS account is needed.

**With Docker** (Docker Desktop and Git):

```bash
git clone https://github.com/shreyanirmal671/CloudVault.git
cd CloudVault
docker compose up --build
```

- Web page: http://localhost:3000
- API docs: http://localhost:8000/docs

Data is kept in the `cloudvault-data` volume; `docker compose down -v` wipes it.

**Without Docker** (Python 3.12 and Node.js LTS), in two terminals:

```bash
# API on http://localhost:8000
cd app/backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn app.main:create_app --factory --reload

# Web page on http://localhost:5173
cd app/frontend
npm ci && npm run dev
```

**Tests and checks:**

```bash
cd app/backend && pytest && ruff check . && ruff format --check .
cd app/frontend && npm run lint && npm run typecheck && npm run build
```

**Kubernetes on the laptop** with kind and Helm: see [`docs/local-kubernetes.md`](docs/local-kubernetes.md).

API reference with examples: [`docs/api.md`](docs/api.md).

---

## Deploy to AWS

> Coming in the AWS phase: the Terraform in `infra/` is not written yet. The steps below are the plan.

Requirements: an AWS account, AWS CLI v2 and Terraform.

```bash
cd infra/envs/dev
terraform init
terraform plan
terraform apply
```

Remove everything when finished:

```bash
terraform destroy
```

After the first setup, deployments run automatically: a pull request runs the tests, `terraform plan` and a Checkov security scan; merging to `main` deploys to dev; prod needs a manual approval.

---

## Cost

The project is designed to run at or near **$0** on the AWS Free plan.

- Serverless services only cost money when they are used
- No NAT Gateway (gateway endpoints are used instead)
- The EC2 instance is stopped when not in use
- An AWS Budget alert at $1 warns before any real spending

---

## Roadmap

- [x] Project setup and repository structure
- [ ] Phase 1: FastAPI app and web page running locally in Docker (`v0.1-local-app`)
- [ ] Phase 2: Serverless deployment on AWS, built by hand (`v0.2-aws-manual`)
- [ ] Phase 3: Full infrastructure in Terraform (dev and prod)
- [ ] Phase 4: CI/CD with GitHub Actions and OIDC (`v1.0-terraform-cicd`)
- [ ] Phase 5: Event-driven processing with EventBridge, SNS and SQS (`v1.1-events`)
- [ ] Phase 6: Custom VPC, EC2 and k3s Kubernetes with Helm (`v1.2-vpc-k8s`)
- [ ] Phase 7: Security auto-remediation and monitoring
- [ ] Phase 8: Demo video and final documentation (`v2.0-release`)

---

## Team

- **Vishvesh Sharma**: [GitHub](https://github.com/VishveshSharma2005) · [LinkedIn](https://www.linkedin.com/in/vishvesh-sharma-ai)

- **Shreya Nirmal**: [GitHub](https://github.com/shreyanirmal671)

---

## License

MIT
