locals {
  function_name = "cloudvault-${var.env}-api"
}

# Created by Terraform (not by Lambda on first run) so it has a retention limit.
resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/lambda/${local.function_name}"
  retention_in_days = 14
}

resource "aws_lambda_function" "api" {
  function_name = local.function_name
  role          = aws_iam_role.api.arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.backend.repository_url}:${var.image_tag}"
  architectures = ["x86_64"]
  memory_size   = 512
  timeout       = 30

  # AWS_REGION is set by Lambda itself; STORAGE_BACKEND=aws is set in the image.
  environment {
    variables = {
      AUTH_MODE             = "cognito"
      COGNITO_USER_POOL_ID  = var.cognito_user_pool_id
      COGNITO_APP_CLIENT_ID = var.cognito_client_id
      S3_BUCKET             = var.bucket_name
      DYNAMODB_TABLE        = var.table_name
      CORS_ORIGINS          = join(",", var.cors_origins)
    }
  }

  depends_on = [
    aws_cloudwatch_log_group.api,
    aws_iam_role_policy_attachment.basic_execution,
  ]
}
