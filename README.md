- Web app: http://localhost:3000
- API docs: http://localhost:8000/docs

**Deploy to AWS**

```bash
# One-time: create a versioned S3 bucket for Terraform state
cd infra/envs/dev
terraform init
terraform apply
```

After the first deployment, every merge to `main` is deployed automatically by GitHub Actions.
Kubernetes track guide: [`docs/local-kubernetes.md`](docs/local-kubernetes.md)

---

## Challenges and fixes

| Challenge | Root cause | Fix |
|---|---|---|
| GitHub Actions could not assume the AWS role | GitHub's OIDC subject now includes owner and repository IDs (found in CloudTrail) | Updated the IAM trust policy to the new subject format |
| Terraform recreated the EC2 instance on every deploy | A stopped instance has no public IP, which forced a replacement | `lifecycle { ignore_changes = [associate_public_ip_address] }` |
| CloudWatch alarms did not send emails | CloudWatch cannot publish to an SNS topic encrypted with the AWS-managed key | Changed the topic encryption and added a topic policy for CloudWatch |
| CloudFront was unavailable on a new account | The account required AWS verification | Hosted the web app on AWS Amplify Hosting |
| The Lambda could not run the container image | Function architecture (arm64) did not match the image (amd64) | Set the function to x86_64 and build images for linux/amd64 |

Design decisions and alternatives: [`docs/decisions.md`](docs/decisions.md)

---

## Roadmap

- [x] Application and Docker setup (`v0.1-local-app`)
- [x] Manual AWS deployment (`v0.2-aws-manual`)
- [x] Terraform and CI/CD with OIDC (`v1.0-terraform-cicd`)
- [x] Event-driven processing (`v1.1-events`)
- [x] VPC, EC2 and Kubernetes with Helm (`v1.2-kubernetes`)
- [x] Security automation and monitoring
- [ ] Demo video

**Future improvements:** GuardDuty, Security Hub, AWS Config, AWS WAF, customer-managed KMS keys, CloudFront, a separate production environment with manual approval.

---

## Team

- **Shreya Nirmal**: [GitHub](https://github.com/shreyanirmal671)
- **Vishvesh Sharma**: [GitHub](https://github.com/VishveshSharma2005) · [LinkedIn](https://www.linkedin.com/in/vishvesh-sharma-ai)

## License

MIT
