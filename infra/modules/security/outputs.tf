output "trail_bucket_name" {
  description = "Bucket that stores the CloudTrail log files."
  value       = aws_s3_bucket.trail.bucket
}

output "security_topic_arn" {
  description = "SNS topic for security alerts."
  value       = aws_sns_topic.alerts.arn
}

output "remediation_function_name" {
  description = "Name of the remediation Lambda function."
  value       = aws_lambda_function.remediation.function_name
}
