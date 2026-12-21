output "worker_name" {
  description = "Name of the upload worker Lambda function."
  value       = aws_lambda_function.worker.function_name
}

output "dlq_url" {
  description = "URL of the dead-letter queue for uploads that could not be processed."
  value       = aws_sqs_queue.dlq.id
}

output "dlq_arn" {
  description = "ARN of the dead-letter queue."
  value       = aws_sqs_queue.dlq.arn
}

output "downloads_topic_arn" {
  description = "ARN of the SNS topic for download notifications."
  value       = aws_sns_topic.downloads.arn
}

output "dlq_name" {
  description = "Name of the dead-letter queue (for CloudWatch metrics)."
  value       = aws_sqs_queue.dlq.name
}
