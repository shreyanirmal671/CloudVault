locals {
  worker_name = "cloudvault-${var.env}-worker"
}

# ---------- Dead-letter queue: events that failed every retry end up here ----------

resource "aws_sqs_queue" "dlq" {
  name                      = "cloudvault-${var.env}-upload-dlq"
  sqs_managed_sse_enabled   = true
  message_retention_seconds = 1209600 # 14 days, the SQS maximum
}

# Only EventBridge, and only for this rule, may put failed events in the queue.
data "aws_iam_policy_document" "dlq" {
  statement {
    sid       = "AllowUploadRule"
    effect    = "Allow"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.dlq.arn]

    principals {
      type        = "Service"
      identifiers = ["events.amazonaws.com"]
    }

    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [aws_cloudwatch_event_rule.upload_created.arn]
    }
  }
}

resource "aws_sqs_queue_policy" "dlq" {
  queue_url = aws_sqs_queue.dlq.id
  policy    = data.aws_iam_policy_document.dlq.json
}

# ---------- Worker role: only what the worker code does ----------

data "aws_iam_policy_document" "assume_role" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "worker" {
  name               = "${local.worker_name}-role"
  assume_role_policy = data.aws_iam_policy_document.assume_role.json
}

resource "aws_iam_role_policy_attachment" "basic_execution" {
  role       = aws_iam_role.worker.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy_attachment" "xray" {
  role       = aws_iam_role.worker.name
  policy_arn = "arn:aws:iam::aws:policy/AWSXRayDaemonWriteAccess"
}

data "aws_iam_policy_document" "worker" {
  statement {
    sid    = "UploadObjects"
    effect = "Allow"
    actions = [
      "s3:GetObject",
      "s3:PutObjectTagging",
      "s3:DeleteObject",
    ]
    resources = ["${var.bucket_arn}/uploads/*"]
  }

  statement {
    sid       = "ListBucket"
    effect    = "Allow"
    actions   = ["s3:ListBucket"]
    resources = [var.bucket_arn]
  }

  statement {
    sid    = "Table"
    effect = "Allow"
    actions = [
      "dynamodb:GetItem",
      "dynamodb:UpdateItem",
    ]
    resources = [var.table_arn]
  }

  # Lambda's own retries send failed events here with the function's role.
  statement {
    sid       = "DeadLetterQueue"
    effect    = "Allow"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.dlq.arn]
  }
}

resource "aws_iam_role_policy" "worker" {
  name   = "data-access"
  role   = aws_iam_role.worker.id
  policy = data.aws_iam_policy_document.worker.json
}

# ---------- Worker Lambda ----------

resource "aws_cloudwatch_log_group" "worker" {
  #checkov:skip=CKV_AWS_158: A customer-managed KMS key costs money; CloudWatch already encrypts logs
  #checkov:skip=CKV_AWS_338: Keeping logs a year costs money; 14 days is enough for a learning project
  name              = "/aws/lambda/${local.worker_name}"
  retention_in_days = 14
}

resource "aws_lambda_function" "worker" {
  #checkov:skip=CKV_AWS_117: A VPC would need a NAT gateway or VPC endpoints, which cost money
  #checkov:skip=CKV_AWS_115: New accounts have a total limit of 10, and AWS refuses reserved concurrency below that
  #checkov:skip=CKV_AWS_272: Lambda code signing does not support container images
  #checkov:skip=CKV_AWS_173: The variables hold no secrets, and Lambda encrypts them with an AWS-managed key
  #checkov:skip=CKV_AWS_116: Failed events already go to the DLQ through the on-failure destination below
  function_name = local.worker_name
  role          = aws_iam_role.worker.arn
  package_type  = "Image"
  image_uri     = "${var.ecr_repository_url}:${var.image_tag}"
  architectures = ["x86_64"]
  memory_size   = 512
  timeout       = 60

  # Same image as the API, different entry point.
  image_config {
    command = ["workers.upload_processor.handler"]
  }

  tracing_config {
    mode = "Active"
  }

  # STORAGE_BACKEND=aws is set in the image; AWS_REGION is set by Lambda.
  environment {
    variables = {
      S3_BUCKET      = var.bucket_name
      DYNAMODB_TABLE = var.table_name
    }
  }

  depends_on = [
    aws_cloudwatch_log_group.worker,
    aws_iam_role_policy_attachment.basic_execution,
    aws_iam_role_policy_attachment.xray,
    aws_iam_role_policy.worker,
  ]
}

# How Lambda retries when the worker itself fails on an event.
resource "aws_lambda_function_event_invoke_config" "worker" {
  function_name          = aws_lambda_function.worker.function_name
  maximum_retry_attempts = 2

  destination_config {
    on_failure {
      destination = aws_sqs_queue.dlq.arn
    }
  }
}

# ---------- EventBridge: "a file landed in uploads/" -> worker ----------

resource "aws_cloudwatch_event_rule" "upload_created" {
  name        = "cloudvault-${var.env}-upload-created"
  description = "New objects under uploads/ in the CloudVault bucket"

  event_pattern = jsonencode({
    source        = ["aws.s3"]
    "detail-type" = ["Object Created"]
    detail = {
      bucket = { name = [var.bucket_name] }
      object = { key = [{ prefix = "uploads/" }] }
    }
  })
}

resource "aws_cloudwatch_event_target" "worker" {
  rule = aws_cloudwatch_event_rule.upload_created.name
  arn  = aws_lambda_function.worker.arn

  # If EventBridge cannot deliver the event to Lambda at all.
  retry_policy {
    maximum_event_age_in_seconds = 3600
    maximum_retry_attempts       = 3
  }

  dead_letter_config {
    arn = aws_sqs_queue.dlq.arn
  }
}

# Lets this rule (and only this rule) call the worker.
resource "aws_lambda_permission" "eventbridge" {
  statement_id  = "AllowUploadCreatedRule"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.worker.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.upload_created.arn
}
