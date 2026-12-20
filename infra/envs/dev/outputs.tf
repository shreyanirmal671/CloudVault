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
