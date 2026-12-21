<div align="center">

# ☁️ CloudVault

**A secure file-sharing platform, built to show real hands-on AWS work:<br/>deployed two ways (serverless and Kubernetes), 100% Infrastructure as Code, shipped by keyless CI/CD, and protected by automated security.**

![AWS](https://img.shields.io/badge/AWS-Cloud-FF9900?logo=amazonwebservices&logoColor=white)
![Terraform](https://img.shields.io/badge/Terraform-IaC-844FBA?logo=terraform&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-OIDC_CI%2FCD-2088FF?logo=githubactions&logoColor=white)
![Kubernetes](https://img.shields.io/badge/k3s-Kubernetes-326CE5?logo=kubernetes&logoColor=white)
![Helm](https://img.shields.io/badge/Helm-Chart-0F1689?logo=helm&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Containers-2496ED?logo=docker&logoColor=white)
![Python](https://img.shields.io/badge/FastAPI-Python_3.12-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-TypeScript-61DAFB?logo=react&logoColor=black)

**Status:** ✅ Deployed on AWS (dev, `ap-southeast-2`) · built and rebuilt from Terraform · every merge deploys automatically

</div>

---

## 📌 What it does

Users **sign up**, **upload files**, get each file **checked automatically**, create **share links that expire on their own**, and receive an **email when someone downloads** their file.

The app is kept small on purpose. **The cloud architecture is the real project:** networking, identity, serverless, events, containers, CI/CD, security automation and monitoring, all on AWS and all written as code.

---

## 📊 By the numbers

| | |
|---|---|
| 🏗️ **11 Terraform modules**, 100+ AWS resources | The whole platform is destroyed and rebuilt from code with one command |
| 🚀 **2 deployment tracks** | Serverless (Lambda) and containers (k3s on EC2), same code, same data |
| 🔐 **0 stored AWS keys** | GitHub Actions logs in to AWS with OIDC and short-lived credentials |
| 🛡️ **0 open inbound ports** | The EC2 server is reached only through SSM Session Manager |
| 🤖 **Auto-remediation in minutes** | Public buckets are re-locked and world-open SSH/RDP rules are revoked automatically |
| 🚨 **6 CloudWatch alarms** + dashboard | Lambda errors, API 5xx, p95 latency, stuck messages, all emailed |
| ✅ **4 GitHub Actions workflows**, 76 backend tests | Tests, Terraform plan on every PR, Checkov security scan, automatic deploy with smoke test |
| 💰 **Runs on the AWS Free plan** | No NAT gateway, pay-per-use services, an EC2 server that stops itself when idle |

---

## 🏛️ Architecture

### Track A: Serverless (the main deployment)

```mermaid
flowchart LR
    user(["👤 User / Browser"])

    subgraph front["Frontend and identity"]
        amp["AWS Amplify Hosting<br/>React + Vite SPA"]
        cog["Amazon Cognito<br/>Hosted UI · OAuth code + PKCE"]
    end

    subgraph api["API"]
        apigw["API Gateway<br/>HTTP API · access logs"]
        lam["Lambda: FastAPI<br/>container image from ECR<br/>X-Ray tracing"]
    end

    subgraph data["Data"]
        s3[("S3<br/>private · versioned · encrypted")]
        ddb[("DynamoDB<br/>single table · TTL")]
    end

    subgraph events["Event-driven processing"]
        eb["EventBridge"]
        worker["Worker Lambda<br/>type + size check"]
        dlq["SQS dead-letter queue"]
        sns["SNS → email<br/>download alerts"]
    end

    user --> amp
    user -- sign in --> cog
    user -- "REST + JWT" --> apigw --> lam
    user -- "presigned upload" --> s3
    lam --> ddb
    lam -- "presigned URLs" --> s3
    lam -- "file downloaded" --> sns
    s3 -- "Object Created" --> eb --> worker
    worker --> ddb
    worker -. "failed events" .-> dlq
```

**How a file moves through the system**

1. The browser signs in through **Cognito** (authorization code flow with PKCE, no secret in the SPA).
2. The API returns a **presigned S3 POST**, so the file goes **straight from the browser to S3**. File bytes never pass through Lambda.
3. S3 emits **Object Created** to **EventBridge**, which runs the **worker Lambda**. It checks the real bytes (magic numbers, not just the extension) and the size, then marks the file **ready** or **rejected** in DynamoDB.
4. The owner creates a **share link**: a random 192-bit token stored in DynamoDB with a **TTL**. The API also checks expiry itself, because TTL deletion can take hours.
5. When someone opens the link, the API returns a **presigned GET** and publishes to **SNS**, which **emails the owner**.

### Track B: Containers on Kubernetes

```mermaid
flowchart LR
    laptop(["💻 Laptop<br/>kubectl + Helm"]) -- "SSM port forwarding<br/>no SSH · no open ports" --> ec2

    subgraph vpc["Custom VPC 10.0.0.0/16 · 2 Availability Zones"]
        subgraph pub["Public subnets"]
            ec2["EC2 t3.small · Ubuntu 24.04<br/>k3s + Traefik Ingress<br/>Helm release: backend + frontend pods"]
        end
        priv["Private subnets<br/>no route to the internet"]
        gwe["Gateway endpoints<br/>S3 · DynamoDB (free)"]
    end

    ec2 -- "pull images" --> ecr["Amazon ECR"]
    ec2 --> gwe
    gwe --> s3[("S3")]
    gwe --> ddb[("DynamoDB")]
```

The **same FastAPI code** runs as a normal container, packaged as a **Helm chart** (Deployments, Services, Ingress, ConfigMap, Secret, HPA, a `helm test` hook). The pods use the **EC2 instance role** (IMDSv2) to reach the **same S3, DynamoDB, SNS and Cognito** as Track A.

### Security and observability (whole account)

```mermaid
flowchart LR
    call["Any AWS API call"] --> ct["CloudTrail<br/>multi-region trail"]
    ct --> rules["EventBridge rules<br/>risky S3 / security group changes"]
    rules --> rem["Remediation Lambda<br/>least privilege"]
    rem -- "re-enable Block Public Access<br/>revoke 0.0.0.0/0 on 22 · 3389" --> fixed["✅ Fixed"]
    rem --> alerts["SNS security alerts → email"]
    cw["CloudWatch alarms<br/>Lambda errors · API 5xx · p95 · DLQ"] --> alerts
    fl["VPC Flow Logs<br/>rejected traffic"] --> logs["CloudWatch Logs"]
```

---

## 🧰 What I built, layer by layer

<details open>
<summary><b>🏗️ Infrastructure as Code (Terraform)</b></summary>

- **11 reusable modules:** `network`, `storage`, `database`, `auth`, `api`, `events`, `frontend`, `compute`, `github-oidc`, `security`, `monitoring`
- **Remote state** in a versioned S3 bucket with **native S3 state locking** (no DynamoDB lock table)
- **Default tags** (`Project`, `Env`, `ManagedBy`) on every resource
- Proved **repeatability**: `terraform destroy` → `terraform apply` → the whole platform came back working
- `lifecycle { ignore_changes }` where AWS changes things on its own (a stopped EC2 instance loses its public IP)
</details>

<details open>
<summary><b>🚀 CI/CD (GitHub Actions)</b></summary>

- **OIDC federation:** GitHub gets short-lived AWS credentials. The IAM trust policy only accepts this repository, matched by owner and repo **IDs** (GitHub's newer, rename-safe subject format)
- **On every pull request:** pytest + ruff, ESLint + TypeScript + build, Docker builds, `helm lint`, `terraform fmt / validate / plan` (the **plan is posted as a PR comment**), and a **Checkov** security scan
- **On merge to `main`:** build and push images to ECR (tagged with the commit SHA) → `terraform apply` → build and deploy the React app to Amplify → **smoke test** `/api/health`
- `concurrency` group, so two deploys never run at the same time
</details>

<details open>
<summary><b>⚡ Serverless and event-driven</b></summary>

- **One container image, three Lambdas** (API, upload worker, security remediation). Only the `CMD` changes
- **API Gateway HTTP API** with a Lambda proxy integration and access logs
- **EventBridge** rule on S3 `Object Created` → worker Lambda with **retries**, a **max event age**, and an **SQS dead-letter queue** (plus a Lambda on-failure destination), so no event is lost silently
- **SNS** for download emails and security alerts
</details>

<details open>
<summary><b>☸️ Containers and Kubernetes</b></summary>

- Docker images run as **non-root** with a **read-only root filesystem** and all Linux capabilities dropped
- **Helm chart** with liveness/readiness probes, a config checksum that rolls pods on change, an optional HPA, and guards that refuse settings which cannot work
- Tested on a local **kind** cluster first (free), including **self-healing**: a deleted pod was replaced in 7 seconds
- Deployed on **k3s on EC2**, installed and managed only through **SSM**, with images pulled from **ECR**
</details>

<details open>
<summary><b>🌐 Networking</b></summary>

- **Custom VPC** `10.0.0.0/16` across **2 Availability Zones**: 2 public and 2 private subnets
- **No NAT gateway** (it would cost ~$32/month): **free S3 and DynamoDB gateway endpoints** instead
- The **default security group is locked down** (no rules)
- EC2 security group: **no inbound rules at all**, outbound 80/443 only
</details>

<details open>
<summary><b>🔐 Security</b></summary>

- **Least privilege everywhere:** one IAM role per Lambda, scoped to the exact bucket prefix (`uploads/*`), table and topic
- **S3:** Block Public Access, ACLs disabled, versioning, SSE-S3 with bucket keys, lifecycle rules, CORS only for known origins
- **Uploads:** the presigned policy pins the object key, content type and size range; object keys never contain user input
- **EC2:** IMDSv2 required, encrypted disk, access only through **SSM Session Manager** (no SSH keys)
- **CloudTrail** (management events, multi-region, log file validation) + **automatic remediation** of risky changes
- **Checkov** on every PR, **ECR image scanning** on push, no secrets in the repository (configuration comes from Terraform outputs and GitHub variables)
</details>

<details open>
<summary><b>📈 Observability and cost control</b></summary>

- **CloudWatch dashboard:** API requests, 4xx/5xx, latency (p50/p95), Lambda invocations, errors and duration, dead-letter queue depth, alarm status
- **6 alarms** (Lambda errors ×3, API 5xx, API p95 latency, DLQ not empty), all emailed through SNS
- **X-Ray tracing** on all Lambdas, **structured JSON logs** with a request ID, log retention set on every log group
- **VPC Flow Logs** for rejected traffic only (keeps them tiny)
- **Credit protector:** a CloudWatch alarm **stops the EC2 server by itself** after about an hour of idling
- **AWS Budget** alert for any unexpected spend
</details>

---

## 🛠️ Tech stack

| Area | Tools |
|---|---|
| **Cloud** | AWS: Lambda, API Gateway, S3, DynamoDB, Cognito, Amplify Hosting, ECR, EventBridge, SNS, SQS, EC2, VPC, IAM, CloudTrail, CloudWatch, X-Ray, Systems Manager |
| **Infrastructure as Code** | Terraform (modules, S3 remote state with locking) |
| **CI/CD** | GitHub Actions, OIDC, Checkov |
| **Containers** | Docker, Kubernetes (k3s, kind), Helm, Traefik |
| **Backend** | Python 3.12, FastAPI, Mangum, boto3, pytest + moto |
| **Frontend** | React, TypeScript, Vite, nginx |

---

## 🧯 Real problems I solved

Every one of these came up during the build, and each taught me something about how AWS behaves in practice.

| Problem | How I found it | Fix |
|---|---|---|
| **GitHub OIDC login was denied** (`Not authorized to perform sts:AssumeRoleWithWebIdentity`) | Read the failed call in **CloudTrail**: GitHub's token subject now includes owner and repo IDs | Updated the IAM trust policy to the new, rename-safe subject format |
| **A deploy removed resources it shouldn't have** | `terraform apply` from `main` while a PR with those resources was still open | Merge first, branch from `main`, let CI be the only thing that applies |
| **The deploy role locked itself out** | An old trust policy from `main` was re-applied by the pipeline, so the next run couldn't log in | One manual apply to restore trust, then CI took over again |
| **Terraform kept recreating the EC2 server** | The plan showed `associate_public_ip_address = false -> true # forces replacement`: stopping an instance releases its public IP | `lifecycle { ignore_changes = [associate_public_ip_address] }` |
| **CloudWatch alarms sent no email** | Alarm history showed `Failed to execute action` on the SNS topic | The AWS-managed SNS key can't be used by CloudWatch: switched the topic's encryption and added a topic policy for `cloudwatch.amazonaws.com` |
| **CloudFront was blocked on a new account** | Account verification required by AWS Support | Hosted the React app on **AWS Amplify Hosting** instead, and automated the zip deploy |
| **The Lambda couldn't run the image** | The function was created as `arm64`, but the image was built for `amd64` | Switched the function to `x86_64`; images are built for `linux/amd64` with provenance disabled, because Lambda rejects image indexes |

More decisions and the alternatives I considered are in [`docs/decisions.md`](docs/decisions.md).

---

## 📸 Screenshots

### The app

<table>
<tr>
<td width="60%"><img src="docs/screenshots/01-Live-App.jpeg" alt="CloudVault running on Amplify"/></td>
<td><img src="docs/screenshots/03-Phone-2.jpeg" width="200" alt="CloudVault on a phone"/> <img src="docs/screenshots/04-Phone.jpeg" width="200" alt="CloudVault on a phone"/></td>
</tr>
<tr>
<td colspan="2"><img src="docs/screenshots/02-Live-App.jpeg" alt="Uploaded file marked ready"/></td>
</tr>
</table>

### Serverless on AWS

| Lambda (container image) | Least-privilege IAM policy |
|---|---|
| ![Lambda](docs/screenshots/05-Lambda.jpeg) | ![IAM](docs/screenshots/06-IAM.jpeg) |
| **S3: versioning + encryption** | **S3: uploaded objects** |
| ![S3](docs/screenshots/07-S3-Bucket.jpeg) | ![S3 objects](docs/screenshots/08-S3-Bucket.jpeg) |
| **DynamoDB single table** | **API health through API Gateway** |
| ![DynamoDB](docs/screenshots/09-DynamoDB.jpeg) | ![API health](docs/screenshots/10-API-Health.jpeg) |

### Infrastructure as Code and CI/CD

| `terraform destroy` | `terraform apply` rebuilds everything |
|---|---|
| ![Destroy](docs/screenshots/11-destroyed-terraform.jpeg) | ![Rebuild](docs/screenshots/12-rebuilt-resources-terraform.jpeg) |
| **The rebuilt platform working again** | **GitHub Actions logged in to AWS with OIDC** |
| ![Proof](docs/screenshots/13-proof-build-resouces.jpeg) | ![OIDC](docs/screenshots/14-github-oidc-login.jpeg) |

### Networking and Kubernetes

| Custom VPC | No SSH: SSM Session Manager |
|---|---|
| ![VPC](docs/screenshots/16-VPC-dashboard.jpeg) | ![SSM](docs/screenshots/17-ssm-session.jpeg) |
| **k3s installed on EC2** | **Helm release running** |
| ![k3s](docs/screenshots/20-k3s-installed.jpeg) | ![Pods](docs/screenshots/18-app-kubernetes.jpeg) |
| **Self-healing: a deleted pod replaced in 7 s** | |
| ![Self-healing](docs/screenshots/19-self-healing.jpeg) | |

### Security, monitoring and alerts

| CloudWatch dashboard | |
|---|---|
| ![Dashboard](docs/screenshots/22-cloudwatch-dashboard.jpeg) | ![Dashboard](docs/screenshots/23-cloudwatch-dashboard-2.jpeg) |

<table>
<tr>
<th>Auto-remediation: open SSH revoked</th>
<th>CloudWatch alarm email</th>
<th>Download notification</th>
</tr>
<tr>
<td><img src="docs/screenshots/21-security-autofixed-email.jpeg" width="230" alt="Security auto-remediation email"/></td>
<td><img src="docs/screenshots/24-cloudwatch-alarm-email.jpeg" width="230" alt="CloudWatch alarm email"/></td>
<td><img src="docs/screenshots/15-noti-download-file.jpeg" width="230" alt="Download notification email"/></td>
</tr>
</table>

---

## 🚀 Deploy it

**Requirements:** an AWS account, AWS CLI v2, Terraform ≥ 1.10, Docker, and (for Track B) kubectl, Helm and the Session Manager plugin.

**1. One-time setup**

```bash
# A versioned S3 bucket for Terraform state (the only thing created by hand)
aws s3api create-bucket --bucket <state-bucket> --region ap-southeast-2 \
  --create-bucket-configuration LocationConstraint=ap-southeast-2
aws s3api put-bucket-versioning --bucket <state-bucket> \
  --versioning-configuration Status=Enabled
```

**2. Build everything**

```bash
cd infra/envs/dev
terraform init
terraform apply        # VPC, S3, DynamoDB, Cognito, ECR, Lambdas, API Gateway, Amplify, alarms...
```

Then push the backend image to ECR and deploy the website with `infra/scripts/deploy-frontend.ps1`.

**3. After that, it's automatic**

Open a pull request → review the Terraform plan comment and checks → merge → GitHub Actions deploys and smoke-tests it.

**Track B (Kubernetes on EC2)**

```bash
aws ec2 start-instances --instance-ids <k3s-instance-id>
# Install k3s once, through Session Manager: curl -sfL https://get.k3s.io | sudo sh -
pwsh infra/scripts/deploy-k3s.ps1        # kubeconfig over SSM, ECR pull secret, helm upgrade --install
aws ec2 stop-instances --instance-ids <k3s-instance-id>
```

Step-by-step guide: [`docs/local-kubernetes.md`](docs/local-kubernetes.md).

**Tear down:** `terraform destroy`

---

## 💻 Run it locally

Everything runs on a laptop for free: files on disk, metadata in SQLite, and a simple dev login. No AWS account needed.

```bash
git clone https://github.com/shreyanirmal671/CloudVault.git
cd CloudVault
docker compose up --build
```

- Web page: http://localhost:3000
- API docs: http://localhost:8000/docs

**Tests and checks**

```bash
cd app/backend && pytest && ruff check . && ruff format --check .
cd app/frontend && npm run lint && npm run typecheck && npm run build
```

**Local Kubernetes** with kind and Helm: [`docs/local-kubernetes.md`](docs/local-kubernetes.md) · **API reference:** [`docs/api.md`](docs/api.md)

---

## 📁 Repository structure

```
CloudVault/
├── app/
│   ├── backend/                FastAPI API, upload worker and security remediation (Python 3.12)
│   │   ├── Dockerfile          Uvicorn image for docker-compose and Kubernetes
│   │   └── Dockerfile.lambda   One Lambda image for the API, worker and remediation handlers
│   └── frontend/               React + TypeScript + Vite, served by nginx
├── infra/
│   ├── modules/                network · storage · database · auth · api · events · frontend
│   │                           compute · github-oidc · security · monitoring
│   ├── envs/dev/               the dev environment (S3 remote state)
│   └── scripts/                deploy-frontend.ps1 · deploy-k3s.ps1
├── k8s/helm/cloudvault/        Helm chart
├── .github/workflows/          ci · terraform-pr · deploy-dev · aws-oidc-test
├── docs/                       design decisions, API reference, Kubernetes guide, screenshots
└── docker-compose.yml          local run (+ docker-compose.aws.yml to use real AWS)
```

---

## 💰 Cost

Built to run on the **AWS Free plan**:

- Serverless services (Lambda, API Gateway, DynamoDB on-demand, SNS, SQS) cost only when used
- **No NAT gateway**: free gateway endpoints instead
- The EC2 server is stopped when not in use, and **an alarm stops it automatically** after an idle hour
- CloudTrail management events only, short log retention, REJECT-only flow logs, ECR keeps the last 10 images

---

## 🗺️ Roadmap

- [x] App + Docker running locally (`v0.1-local-app`)
- [x] Serverless deployment on AWS, built by hand first (`v0.2-aws-manual`)
- [x] Everything rewritten in Terraform, with OIDC CI/CD and automatic deploys (`v1.0-terraform-cicd`)
- [x] Event-driven processing: EventBridge, worker Lambda, SQS DLQ, SNS emails (`v1.1-events`)
- [x] Custom VPC, EC2 and k3s Kubernetes with Helm (`v1.2-kubernetes`)
- [x] CloudTrail, auto-remediation, CloudWatch alarms, dashboard and flow logs
- [ ] Demo video

**What I'd add with a budget:** GuardDuty, Security Hub, AWS Config rules, AWS WAF, customer-managed KMS keys, CloudFront in front of the site, and a separate prod environment with a manual approval step.

---

## 👥 Team

- **Shreya Nirmal**: [GitHub](https://github.com/shreyanirmal671)
- **Vishvesh Sharma**: [GitHub](https://github.com/VishveshSharma2005) · [LinkedIn](https://www.linkedin.com/in/vishvesh-sharma-ai)

---

## 📄 License

MIT
