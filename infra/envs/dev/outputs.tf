output "files_bucket_name" {
  description = "Name of the uploads bucket."
  value       = module.storage.bucket_name
}

output "table_name" {
  description = "Name of the DynamoDB table."
  value       = module.database.table_name
}

output "api_role_arn" {
  description = "ARN of the API Lambda execution role."
  value       = module.api.role_arn
}

output "api_url" {
  description = "Base URL of the HTTP API."
  value       = module.api.api_url
}

output "ecr_repository_url" {
  description = "URL to push the backend image to."
  value       = module.api.ecr_repository_url
}

output "frontend_ecr_repository_url" {
  description = "URL to push the frontend (nginx) image to."
  value       = module.api.frontend_ecr_repository_url
}

output "cognito_user_pool_id" {
  description = "ID of the Cognito user pool."
  value       = module.auth.user_pool_id
}

output "cognito_client_id" {
  description = "ID of the Cognito web app client."
  value       = module.auth.client_id
}

output "cognito_domain_url" {
  description = "Full https URL of the Cognito hosted sign-in domain."
  value       = module.auth.domain_url
}

output "frontend_url" {
  description = "Public https address of the website."
  value       = module.frontend.frontend_url
}

output "amplify_app_id" {
  description = "ID of the Amplify app."
  value       = module.frontend.app_id
}

output "amplify_branch_name" {
  description = "Amplify branch that serves the website."
  value       = module.frontend.branch_name
}

output "downloads_topic_arn" {
  description = "SNS topic for download notifications."
  value       = module.events.downloads_topic_arn
}

output "worker_name" {
  description = "Name of the upload worker Lambda function."
  value       = module.events.worker_name
}

output "dlq_url" {
  description = "Dead-letter queue for uploads the worker could not process."
  value       = module.events.dlq_url
}

output "github_actions_role_arn" {
  description = "ARN of the role GitHub Actions assumes (save it as the AWS_ROLE_ARN repository variable)."
  value       = module.github_oidc.role_arn
}

output "vpc_id" {
  description = "ID of the CloudVault VPC."
  value       = module.network.vpc_id
}

output "public_subnet_ids" {
  description = "IDs of the public subnets."
  value       = module.network.public_subnet_ids
}

output "private_subnet_ids" {
  description = "IDs of the private subnets."
  value       = module.network.private_subnet_ids
}

output "k3s_instance_id" {
  description = "ID of the k3s server (use it with SSM Session Manager)."
  value       = module.compute.instance_id
}

output "k3s_role_name" {
  description = "Name of the k3s server's IAM role."
  value       = module.compute.role_name
}

output "trail_bucket_name" {
  description = "Bucket that stores the CloudTrail log files."
  value       = module.security.trail_bucket_name
}

output "security_topic_arn" {
  description = "SNS topic for security alerts."
  value       = module.security.security_topic_arn
}

output "remediation_function_name" {
  description = "Name of the remediation Lambda function."
  value       = module.security.remediation_function_name
}

output "dashboard_url" {
  description = "Link to the CloudVault CloudWatch dashboard."
  value       = module.monitoring.dashboard_url
}
