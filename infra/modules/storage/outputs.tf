output "bucket_name" {
  description = "Name of the uploads bucket."
  value       = aws_s3_bucket.files.bucket
}

output "bucket_arn" {
  description = "ARN of the uploads bucket."
  value       = aws_s3_bucket.files.arn
}
