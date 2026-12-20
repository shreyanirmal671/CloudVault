locals {
  function_name = "cloudvault-${var.env}-api"
}

# Created by Terraform (not by Lambda on first run) so it has a retention limit.
resource "aws_cloudwatch_log_group" "api" {
  #checkov:skip=CKV_AWS_158: A customer-managed KMS key costs money; CloudWatch already encrypts logs
  #checkov:skip=CKV_AWS_338: Keeping logs a year costs money; 14 days is enough for a learning project
  name              = "/aws/lambda/${local.function_name}"
  retention_in_days = 14
}

resource "aws_lambda_function" "api" {
  #checkov:skip=CKV_AWS_117: A VPC would need a NAT gateway (about 45 USD a month) to reach Cognito
  #checkov:skip=CKV_AWS_116: API Gateway calls the function synchronously, so a dead-letter queue is never used
  #checkov:skip=CKV_AWS_115: New accounts have a total limit of 10, and AWS refuses reserved concurrency below that
  #checkov:skip=CKV_AWS_272: Lambda code signing does not support container images
  #checkov:skip=CKV_AWS_173: The variables hold no secrets, and Lambda encrypts them with an AWS-managed key
  function_name = local.function_name
  role          = aws_iam_role.api.arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.backend.repository_url}:${var.image_tag}"
  architectures = ["x86_64"]
  memory_size   = 512
  timeout       = 30

  # X-Ray traces show where each request spends its time (free tier: 100,000 traces a month).
  tracing_config {
    mode = "Active"
  }

  # AWS_REGION is set by Lambda itself; STORAGE_BACKEND=aws is set in the image.
  environment {
    variables = {
      AUTH_MODE             = "cognito"
      COGNITO_USER_POOL_ID  = var.cognito_user_pool_id
      COGNITO_APP_CLIENT_ID = var.cognito_client_id
      S3_BUCKET             = var.bucket_name
      DYNAMODB_TABLE        = var.table_name
      CORS_ORIGINS          = join(",", var.cors_origins)
      SNS_TOPIC_ARN         = var.sns_topic_arn
    }
  }

  depends_on = [
    aws_cloudwatch_log_group.api,
    aws_iam_role_policy_attachment.basic_execution,
    aws_iam_role_policy_attachment.xray,
  ]
}
