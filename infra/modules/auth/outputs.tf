output "user_pool_id" {
  description = "ID of the Cognito user pool."
  value       = aws_cognito_user_pool.main.id
}

output "client_id" {
  description = "ID of the web app client."
  value       = aws_cognito_user_pool_client.web.id
}

output "domain_url" {
  description = "Full https URL of the hosted sign-in page domain."
  value       = "https://${aws_cognito_user_pool_domain.main.domain}.auth.${data.aws_region.current.region}.amazoncognito.com"
}

output "user_pool_arn" {
  description = "ARN of the Cognito user pool (for IAM policies)."
  value       = aws_cognito_user_pool.main.arn
}
