output "role_arn" {
  description = "ARN of the Lambda execution role."
  value       = aws_iam_role.api.arn
}

output "role_name" {
  description = "Name of the Lambda execution role."
  value       = aws_iam_role.api.name
}
