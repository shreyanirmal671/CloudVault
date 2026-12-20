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
