<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:0f2027,50:203a43,100:2c5364&height=220&section=header&text=CloudVault&fontSize=64&fontColor=ffffff&animation=fadeIn&desc=Secure%20File%20Sharing%20Platform%20on%20AWS&descAlignY=68&descSize=20" width="100%"/>

**Upload. Share. Expire. Get notified.**<br/>
A secure file-sharing platform engineered on AWS, deployed through two independent architectures,<br/>fully automated with Terraform and GitHub Actions.

<br/>

![AWS](https://img.shields.io/badge/Amazon_Web_Services-FF9900?style=for-the-badge&logo=amazonwebservices&logoColor=white)
![Terraform](https://img.shields.io/badge/Terraform-844FBA?style=for-the-badge&logo=terraform&logoColor=white)
![Kubernetes](https://img.shields.io/badge/Kubernetes-326CE5?style=for-the-badge&logo=kubernetes&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-2088FF?style=for-the-badge&logo=githubactions&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white)

[![Live Demo](https://img.shields.io/badge/🚀_Live_Demo-...)](https://main.dup1o8pkapzxr.amplifyapp.com)

18  <sub>Sign in → Sign up → verify your email → upload and share a file</sub>

</div>

---

## About the project

CloudVault lets users securely upload files, share them through links that expire automatically, and receive an email whenever a shared file is downloaded.

The application itself is deliberately simple. **The cloud architecture and working is the real work:** a production-style AWS platform with private networking, managed identity, event-driven processing, containers, automated security response and full observability, all defined as code and delivered through a keyless CI/CD pipeline.

<div align="center">

| 🔐 Secure sign-in | ☁️ Direct cloud uploads | 🔗 Self-expiring links | 📧 Download alerts |
|:---:|:---:|:---:|:---:|
| Managed user accounts with Amazon Cognito | Files go straight to Amazon S3, encrypted and private | Links expire on their own, no cleanup needed | The owner is emailed when a file is downloaded |

</div>

---

## At a glance

<div align="center">

| **11** | **100+** | **2** | **0** | **6** |
|:---:|:---:|:---:|:---:|:---:|
| Terraform modules | AWS resources managed as code | Deployment architectures | Stored AWS keys or open server ports | CloudWatch alarms with email alerts |

</div>

---

## Two ways to run the same platform

CloudVault runs the **same application code against the same data** in two different ways. Together they show both sides of modern cloud engineering: fully managed serverless services, and self-managed containers on Kubernetes.

### Method 1 · Serverless architecture

The primary deployment. There are no servers to manage: every component scales automatically and costs nothing while idle.

| Layer | AWS service | Role in the platform |
|---|---|---|
| Web hosting | **AWS Amplify Hosting** | Serves the React web application over HTTPS |
| Identity | **Amazon Cognito** | Sign-up and sign-in with OAuth 2.0 and PKCE |
| API | **Amazon API Gateway** + **AWS Lambda** | Receives requests and runs the FastAPI application as a container |
| Images | **Amazon ECR** | Stores the container images built by the pipeline |
| Storage | **Amazon S3** | Holds files privately; uploads and downloads use short-lived presigned URLs |
| Database | **Amazon DynamoDB** | Stores file details and share links, with automatic expiry (TTL) |
| Processing | **Amazon EventBridge** + **Lambda worker** | Validates every new upload automatically |
| Reliability | **Amazon SQS** | Dead-letter queue that keeps any event that could not be processed |
| Notifications | **Amazon SNS** | Emails the owner when a shared file is downloaded |

```mermaid
flowchart LR
    user(["👤 User"])

    subgraph Frontend["Frontend & Identity"]
        amp["AWS Amplify<br/>React app"]
        cog["Amazon Cognito<br/>Sign-in"]
    end

    subgraph Compute["API Layer"]
        apigw["API Gateway"]
        lam["AWS Lambda<br/>FastAPI"]
    end

    subgraph Storage["Data Layer"]
        s3[("Amazon S3<br/>Files")]
        ddb[("DynamoDB<br/>Metadata & links")]
    end

    subgraph Events["Event Processing"]
        eb["EventBridge"]
        worker["Worker Lambda<br/>Validation"]
        dlq["SQS<br/>Dead-letter queue"]
        sns["Amazon SNS<br/>Email alerts"]
    end

    user --> amp
    user --> cog
    user -->|API requests| apigw --> lam
    user -->|Direct upload| s3
    lam --> ddb
    lam -->|Presigned URLs| s3
    lam -->|Download alert| sns
    s3 -->|New file| eb --> worker --> ddb
    worker -.->|Failures| dlq

    classDef aws fill:#FF9900,stroke:#232F3E,color:#232F3E,stroke-width:1px
    classDef data fill:#3B48CC,stroke:#232F3E,color:#ffffff
    classDef evt fill:#E7157B,stroke:#232F3E,color:#ffffff
    class amp,cog,apigw,lam aws
    class s3,ddb data
    class eb,worker,dlq,sns evt
```

**How it works:** a user signs in through Cognito and uploads a file directly to S3 using a presigned URL. S3 announces the new file to EventBridge, which triggers a worker that validates the file and marks it ready. When the owner shares the file, a time-limited link is stored in DynamoDB; when someone downloads it, SNS emails the owner.

<br/>

### Method 2 · Kubernetes on Amazon EC2

The same application packaged as containers and deployed with Helm onto a Kubernetes cluster that runs inside a private network built from scratch.

| Layer | Technology | Role in the platform |
|---|---|---|
| Network | **Amazon VPC** | Custom network across two Availability Zones, with public and private subnets |
| Private routing | **VPC gateway endpoints** | Keep S3 and DynamoDB traffic inside the AWS network |
| Server | **Amazon EC2** (Ubuntu) | Hosts the Kubernetes cluster |
| Orchestration | **k3s Kubernetes** | Runs, scales and self-heals the application containers |
| Packaging | **Helm** | Deploys the backend, frontend, services and ingress as one release |
| Traffic routing | **Traefik Ingress** | Sends API calls to the backend and page requests to the frontend |
| Secure access | **AWS Systems Manager** | Server access and tunnelling without SSH keys or open ports |
| Shared services | **S3, DynamoDB, Cognito, SNS, ECR** | The same data, users and images as the serverless method |

```mermaid
flowchart LR
    admin(["💻 Engineer<br/>kubectl & Helm"])

    subgraph VPC["Amazon VPC · 10.0.0.0/16 · 2 Availability Zones"]
        subgraph Public["Public subnet"]
            subgraph EC2["Amazon EC2 · k3s cluster"]
                ing["Traefik Ingress"]
                fe["Frontend pod"]
                be["Backend pod"]
            end
        end
        subgraph Private["Private subnets"]
            reserved["Isolated<br/>no internet route"]
        end
        gwe["Gateway endpoints"]
    end

    ssm["AWS Systems Manager<br/>Session Manager"]
    ecr["Amazon ECR"]
    s3[("Amazon S3")]
    ddb[("DynamoDB")]

    admin -->|Secure tunnel| ssm --> ing
    ing --> fe
    ing --> be
    ecr -->|Images| EC2
    be --> gwe
    gwe --> s3
    gwe --> ddb

    classDef k8s fill:#326CE5,stroke:#1a3c7a,color:#ffffff
    classDef aws fill:#FF9900,stroke:#232F3E,color:#232F3E
    classDef data fill:#3B48CC,stroke:#232F3E,color:#ffffff
    class ing,fe,be k8s
    class ssm,ecr,gwe aws
    class s3,ddb data
```

**How it works:** the engineer connects through a secure Systems Manager tunnel, so the server never exposes SSH or any public port. Helm installs the application, Traefik routes traffic to the right pod, and Kubernetes automatically replaces any pod that fails. The pods reach S3 and DynamoDB privately through gateway endpoints, using the server's IAM role instead of stored keys.

<br/>

### Comparing the two methods

| | Method 1 · Serverless | Method 2 · Kubernetes on EC2 |
|---|---|---|
| **Compute** | AWS Lambda | k3s on Amazon EC2 |
| **Scaling** | Automatic, per request | Pods and replicas managed by Kubernetes |
| **Networking** | Fully managed by AWS | Custom VPC, subnets and gateway endpoints |
| **Operations** | No servers to maintain | Full control over the runtime |
| **Cost model** | Pay only when used | Pay while the server runs (stopped when idle) |
| **Best suited for** | Spiky, event-driven workloads | Steady workloads and portable containers |

---

## Platform foundations

These capabilities support both deployment methods.

### ⚙️ Infrastructure as Code

The complete platform is described in **11 Terraform modules**: network, storage, database, auth, api, events, frontend, compute, github-oidc, security and monitoring. State is stored remotely in Amazon S3 with locking, every resource is tagged, and the entire environment can be destroyed and recreated from code.

### 🚀 Automated delivery

```mermaid
flowchart LR
    pr["Pull request"] --> checks["Tests · Builds<br/>Terraform plan<br/>Security scan"]
    checks --> review["Review & merge"]
    review --> build["Build images<br/>push to ECR"]
    build --> infra["Terraform apply"]
    infra --> web["Deploy web app<br/>to Amplify"]
    web --> verify["Health check ✅"]

    classDef step fill:#2088FF,stroke:#0b4a9e,color:#ffffff
    class pr,checks,review,build,infra,web,verify step
```

Every pull request is tested, its infrastructure changes are previewed with `terraform plan`, and the code is scanned with Checkov. Merging to `main` deploys the platform automatically. GitHub Actions authenticates to AWS through **OIDC**, so no long-lived AWS credentials exist anywhere.

### 🛡️ Security by design

- **Least-privilege access:** every component has its own IAM role, limited to exactly the resources it needs
- **Protected data:** private, encrypted and versioned S3 storage with time-limited access links
- **Hardened network:** no open inbound ports, no SSH keys, and access only through AWS Systems Manager
- **Automated response:** AWS CloudTrail records account activity, and an EventBridge-triggered Lambda instantly reverses risky changes, such as a public storage bucket or an SSH port opened to the internet, then sends an alert
- **Secure containers:** images are scanned in ECR and run as non-root users with read-only file systems

### 📊 Observability

- A **CloudWatch dashboard** with API traffic, error rates, latency and function performance
- **CloudWatch alarms** that email the team about function errors, API errors, slow responses and unprocessed events
- **AWS X-Ray** tracing, structured logs, and **VPC Flow Logs** for network visibility
- **Cost safeguards:** budget alerts, and a server that switches itself off when idle

---

## Tech stack

<div align="center">

<img src="https://skillicons.dev/icons?i=aws,terraform,kubernetes,docker,githubactions,python,fastapi,react,ts,vite,nginx&perline=11" />

| Cloud | Infrastructure & Delivery | Containers | Application |
|:---:|:---:|:---:|:---:|
| Lambda · API Gateway · S3 · DynamoDB · Cognito · Amplify · ECR · EventBridge · SNS · SQS · EC2 · VPC · IAM · CloudTrail · CloudWatch · X-Ray · Systems Manager | Terraform · GitHub Actions · OIDC · Checkov | Docker · Kubernetes (k3s) · Helm · Traefik | Python · FastAPI · React · TypeScript · Vite |

</div>

---

## Screenshots

| Live application | Serverless API on Lambda | Least-privilege IAM policy |
|:---:|:---:|:---:|
| ![App](docs/screenshots/01-Live-App.jpeg) | ![Lambda](docs/screenshots/05-Lambda.jpeg) | ![IAM](docs/screenshots/06-IAM.jpeg) |
| **Encrypted S3 storage** | **DynamoDB table** | **Infrastructure rebuilt from code** |
| ![S3](docs/screenshots/07-S3-Bucket.jpeg) | ![DynamoDB](docs/screenshots/09-DynamoDB.jpeg) | ![Terraform](docs/screenshots/12-rebuilt-resources-terraform.jpeg) |
| **Keyless login from GitHub Actions** | **Custom VPC** | **Kubernetes on EC2** |
| ![OIDC](docs/screenshots/14-github-oidc-login.jpeg) | ![VPC](docs/screenshots/16-VPC-dashboard.jpeg) | ![k3s](docs/screenshots/20-k3s-installed.jpeg) |
| **Kubernetes self-healing** | **CloudWatch dashboard** | **Secure server access** |
| ![Self-healing](docs/screenshots/19-self-healing.jpeg) | ![Dashboard](docs/screenshots/22-cloudwatch-dashboard.jpeg) | ![SSM](docs/screenshots/17-ssm-session.jpeg) |

<div align="center">

| Mobile view | Automated security alert | Monitoring alarm | Download notification |
|:---:|:---:|:---:|:---:|
| <img src="docs/screenshots/04-Phone.jpeg" width="170"/> | <img src="docs/screenshots/21-security-autofixed-email.jpeg" width="170"/> | <img src="docs/screenshots/24-cloudwatch-alarm-email.jpeg" width="170"/> | <img src="docs/screenshots/15-noti-download-file.jpeg" width="170"/> |

</div>

---

## Getting started

**Run locally** with Docker (no AWS account needed):

```bash
git clone https://github.com/shreyanirmal671/CloudVault.git
cd CloudVault
docker compose up --build
```

Open the app at `http://localhost:3000` and the API documentation at `http://localhost:8000/docs`.

**Deploy to AWS:**

```bash
cd infra/envs/dev
terraform init
terraform apply
```

After the first deployment, every merge to `main` is deployed automatically.

---

## Project structure

```
CloudVault/
├── app/backend/          FastAPI application, upload worker and security automation
├── app/frontend/         React web application
├── infra/modules/        11 Terraform modules
├── infra/envs/dev/       Development environment
├── k8s/helm/cloudvault/  Helm chart for Kubernetes
├── .github/workflows/    CI/CD pipelines
└── docs/                 Architecture decisions, API reference and guides
```

---

## Team

| | |
|:---:|:---|
| **Shreya Nirmal** | [GitHub](https://github.com/shreyanirmal671) · [LinkedIn](https://www.linkedin.com/in/shreya-nirmal-6605043a9) |
| **Vishvesh Sharma** | [GitHub](https://github.com/VishveshSharma2005) · [LinkedIn](https://www.linkedin.com/in/vishvesh-sharma-ai) |

<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:2c5364,50:203a43,100:0f2027&height=120&section=footer" width="100%"/>

</div>
