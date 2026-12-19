# Design decisions

One entry per decision: **what** we chose, **why**, and **what else** we considered.
Add a row whenever you make a choice someone might ask about in an interview.

## Application

| # | Decision | Why | Alternative considered |
| --- | --- | --- | --- |
| 1 | **Storage behind interfaces** (`BlobStore`, `MetadataStore`, `Notifier`) with local and AWS implementations chosen by `STORAGE_BACKEND` | The same API code runs on a laptop (disk + SQLite, no services) and on AWS (S3 + DynamoDB + SNS). Tests run both paths without real AWS | Only AWS code, tested against LocalStack: needs another container and does not give a fast laptop loop |
| 2 | **Presigned S3 POST for uploads**, presigned GET for downloads | File bytes never pass through Lambda (6 MB payload limit, paid duration). The signed policy pins the object key, the content type and a size range, so the browser cannot change them | Upload through the API: simple, but hits Lambda limits and costs. Presigned PUT: cannot enforce a size range |
| 3 | **Single-table DynamoDB**: files `USER#<id> / FILE#<id>`, links `SHARE#<token> / META`, plus a `USER#<id> / SHARE#<file>#<token>` reference item | One table, no secondary index. "List my files" is one Query; "open a link" is one GetItem; "delete a file and all its links" is one Query + batch delete | One table per entity (more resources and IAM), or a GSI on `file_id` (extra cost and eventual consistency) |
| 4 | **DynamoDB TTL on `expires_at`, and an expiry check in code** | TTL deletes expired items for free but can take hours (even days), so the API also returns 410 when `expires_at` has passed | A scheduled cleanup Lambda: more code and cost for the same result |
| 5 | **Dev auth vs Cognito auth** (`AUTH_MODE`) | `dev` trusts an `X-Dev-User` header so the app runs offline and owner isolation is easy to test; `cognito` verifies access tokens (signature via cached JWKS, issuer, `token_use=access`, `client_id`). The Lambda entry point refuses to start in dev mode and the app logs a warning | Always Cognito: needs AWS for every local run. API Gateway's JWT authorizer alone: works, but the app should not trust its network position (defence in depth, and Track B has no API Gateway) |
| 6 | **Same code and dependencies for Lambda and Kubernetes**; two thin images (`Dockerfile` with Uvicorn, `Dockerfile.lambda` with Mangum) | The FastAPI app, worker and remediation code are identical everywhere; only the entry point differs. One Lambda image serves three functions by changing `CMD` | A single image with the AWS Lambda Web Adapter: one image literally, but an extra layer to explain; kept as a possible later step |
| 7 | **Upload checks shared by the API and the worker** (`app/processing.py`): declared type allow-list + size limit, then magic-byte sniffing of the stored bytes | One set of rules. Checking the real bytes catches a `.exe` renamed to `.pdf`. Local mode runs the check right after the upload so it behaves end to end | Trusting the browser's content type only; or a malware scanner (ClamAV) - a good later step, too heavy for now |
| 8 | **Object keys are `uploads/<user_id>/<file_id>`**, never the filename | User input cannot create path traversal or odd S3 keys; the worker can find the owner and record from the key alone. The filename is cleaned and only used for display and `Content-Disposition` | Keys with the original filename: readable in the console, but unsafe and needs escaping |
| 9 | **Download links are random 32-character tokens** (`secrets.token_urlsafe(24)`), redacted from logs | 192 bits of randomness cannot be guessed; logs never leak a working link | Signed URLs with the expiry inside: cannot be revoked or counted |
| 10 | **Notifications through one SNS topic** | Email subscription in minutes, no domain or SES verification needed; the message says which owner and file | Amazon SES with per-user email: better for many users, needs a verified domain |
| 11 | **Structured JSON logs with a request id** | CloudWatch Logs Insights can filter by field; the `X-Request-ID` header ties a user report to the log lines | Plain text logs: harder to query |

## Security automation

| # | Decision | Why | Alternative considered |
| --- | --- | --- | --- |
| 12 | **Event-driven auto-remediation Lambda** (CloudTrail via EventBridge) | Fixes risky changes within seconds: re-enables S3 Block Public Access, revokes exactly the world-open 22/3389 rule (other rules stay), alerts on root login. Idempotent and safe if the resource is gone | AWS Config rules with SSM remediation: managed, but costs per rule evaluation |

## Containers and Kubernetes

| # | Decision | Why | Alternative considered |
| --- | --- | --- | --- |
| 13 | **Non-root, read-only containers** (UID 10001, `readOnlyRootFilesystem`, all capabilities dropped) | Limits what an attacker can do after a compromise; Checkov and kube-score look for this | Default root containers |
| 14 | **Helm chart refuses combinations that cannot work** (HPA or several replicas with local storage, AWS mode without bucket/table, Cognito without ids) | Fails at `helm template` time instead of producing pods that silently lose data | Documenting the rules only |
| 15 | **Traefik Ingress by default** | It ships with k3s, so no extra controller to install on the small EC2 instance | ingress-nginx: popular, but one more component to run |
| 16 | **Frontend reads `/config.json` at runtime** | One build works locally, on kind, on k3s and on S3 + CloudFront; Helm mounts it from a ConfigMap | Build-time `VITE_*` variables: a rebuild per environment |

## AWS deployment

| # | Decision | Why | Alternative considered |
| --- | --- | --- | --- |
| 17 | **Region: `ap-southeast-2` (Sydney)** | The Free plan project is locked to one region | `ap-south-1` (Mumbai), the region first planned in the roadmap |
| 18 | **Frontend hosted on AWS Amplify Hosting (zip upload)** | CloudFront was blocked on the new account pending AWS verification | S3 + CloudFront |
