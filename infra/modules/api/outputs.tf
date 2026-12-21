output "role_arn" {
  description = "ARN of the Lambda execution role."
  value       = aws_iam_role.api.arn
}

output "role_name" {
  description = "Name of the Lambda execution role."
  value       = aws_iam_role.api.name
}

output "ecr_repository_url" {
  description = "URL to push the backend image to."
  value       = aws_ecr_repository.backend.repository_url
}

output "frontend_ecr_repository_url" {
  description = "URL to push the frontend (nginx) image to."
  value       = aws_ecr_repository.frontend.repository_url
}

output "api_url" {
  description = "Base URL of the HTTP API."
  value       = aws_apigatewayv2_stage.default.invoke_url
}

output "lambda_name" {
  description = "Name of the API Lambda function."
  value       = aws_lambda_function.api.function_name
}

output "api_id" {
  description = "ID of the HTTP API (for CloudWatch metrics)."
  value       = aws_apigatewayv2_api.api.id
}
