# Free by design: one trail with management events only (the first copy is free),
# no data events, no CloudWatch Logs delivery, no KMS customer keys.

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  account_id       = data.aws_caller_identity.current.account_id
  region           = data.aws_region.current.region
  trail_name       = "cloudvault-${var.env}"
  trail_arn        = "arn:aws:cloudtrail:${local.region}:${local.account_id}:trail/${local.trail_name}"
  remediation_name = "cloudvault-${var.env}-remediation"
}

# ---------- Bucket for CloudTrail log files ----------

resource "aws_s3_bucket" "trail" {
  #checkov:skip=CKV_AWS_18: Access logging needs another bucket and costs money; this bucket already holds audit logs
  #checkov:skip=CKV_AWS_144: Cross-region replication doubles storage cost; not needed for a learning project
  #checkov:skip=CKV_AWS_145: A customer-managed KMS key costs money; SSE-S3 (AES-256) is enabled below
  #checkov:skip=CKV2_AWS_62: Nothing processes the log files, so event notifications have no consumer
  bucket        = "cloudvault-${var.env}-trail-${local.account_id}"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "trail" {
  bucket = aws_s3_bucket.trail.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "trail" {
  bucket = aws_s3_bucket.trail.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_versioning" "trail" {
  bucket = aws_s3_bucket.trail.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "trail" {
  bucket = aws_s3_bucket.trail.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "trail" {
  bucket = aws_s3_bucket.trail.id

  rule {
    id     = "expire-logs"
    status = "Enabled"

    filter {}

    expiration {
      days = 90
    }

    # With versioning on, expired logs become old versions; remove those too.
    noncurrent_version_expiration {
      noncurrent_days = 7
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }

  depends_on = [aws_s3_bucket_versioning.trail]
}

# What CloudTrail needs, and only for this one trail.
data "aws_iam_policy_document" "trail_bucket" {
  statement {
    sid       = "CloudTrailAclCheck"
    effect    = "Allow"
    actions   = ["s3:GetBucketAcl"]
    resources = [aws_s3_bucket.trail.arn]

    principals {
      type        = "Service"
      identifiers = ["cloudtrail.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceArn"
      values   = [local.trail_arn]
    }
  }

  statement {
    sid       = "CloudTrailWrite"
    effect    = "Allow"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.trail.arn}/AWSLogs/${local.account_id}/*"]

    principals {
      type        = "Service"
      identifiers = ["cloudtrail.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "s3:x-amz-acl"
      values   = ["bucket-owner-full-control"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceArn"
      values   = [local.trail_arn]
    }
  }
}

resource "aws_s3_bucket_policy" "trail" {
  bucket = aws_s3_bucket.trail.id
  policy = data.aws_iam_policy_document.trail_bucket.json

  depends_on = [aws_s3_bucket_public_access_block.trail]
}

# ---------- The trail ----------

resource "aws_cloudtrail" "main" {
  #checkov:skip=CKV_AWS_35: A customer-managed KMS key costs money; the bucket uses SSE-S3
  #checkov:skip=CKV2_AWS_10: CloudWatch Logs delivery is charged per GB; EventBridge already gets the events for free
  #checkov:skip=CKV_AWS_252: SNS per-log-file notifications don't fit; alerts come from the remediation function
  name                          = local.trail_name
  s3_bucket_name                = aws_s3_bucket.trail.id
  is_multi_region_trail         = true
  include_global_service_events = true
  enable_log_file_validation    = true

  # Management events only: data events (every S3 object read/write) cost money.
  event_selector {
    read_write_type           = "All"
    include_management_events = true
  }

  depends_on = [aws_s3_bucket_policy.trail]
}

# ---------- Security alerts ----------

resource "aws_sns_topic" "alerts" {
  #checkov:skip=CKV_AWS_26: CloudWatch alarms cannot publish to topics encrypted with the AWS managed SNS key, and a customer-managed key costs money
  name = "cloudvault-${var.env}-security-alerts"
}

# Who may publish: the account itself (SNS's default access) plus CloudWatch
# alarms from this account whose names start with cloudvault-.
data "aws_iam_policy_document" "alerts_topic" {
  statement {
    sid    = "AccountOwnerDefaultAccess"
    effect = "Allow"
    actions = [
      "SNS:GetTopicAttributes",
      "SNS:SetTopicAttributes",
      "SNS:AddPermission",
      "SNS:RemovePermission",
      "SNS:DeleteTopic",
      "SNS:Subscribe",
      "SNS:ListSubscriptionsByTopic",
      "SNS:Publish",
    ]
    resources = [aws_sns_topic.alerts.arn]

    principals {
      type        = "AWS"
      identifiers = ["*"]
    }

    condition {
      test     = "StringEquals"
      variable = "AWS:SourceOwner"
      values   = [local.account_id]
    }
  }

  statement {
    sid       = "CloudWatchAlarms"
    effect    = "Allow"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerts.arn]

    principals {
      type        = "Service"
      identifiers = ["cloudwatch.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }

    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = ["arn:aws:cloudwatch:${local.region}:${local.account_id}:alarm:cloudvault-*"]
    }
  }
}

resource "aws_sns_topic_policy" "alerts" {
  arn    = aws_sns_topic.alerts.arn
  policy = data.aws_iam_policy_document.alerts_topic.json
}

resource "aws_sns_topic_subscription" "email" {
  count = var.notification_email == "" ? 0 : 1

  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.notification_email
}

# ---------- Remediation role: only the three calls remediation.py makes ----------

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

resource "aws_iam_role" "remediation" {
  name               = "${local.remediation_name}-role"
  assume_role_policy = data.aws_iam_policy_document.assume_role.json
}

resource "aws_iam_role_policy_attachment" "basic_execution" {
  role       = aws_iam_role.remediation.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy_attachment" "xray" {
  role       = aws_iam_role.remediation.name
  policy_arn = "arn:aws:iam::aws:policy/AWSXRayDaemonWriteAccess"
}

data "aws_iam_policy_document" "remediation" {
  # s3.put_public_access_block: turn Block Public Access back on for any bucket.
  statement {
    sid       = "BlockPublicBuckets"
    effect    = "Allow"
    actions   = ["s3:PutBucketPublicAccessBlock"]
    resources = ["arn:aws:s3:::*"]
  }

  # ec2.revoke_security_group_ingress: remove a world-open 22/3389 rule.
  statement {
    sid       = "RevokeOpenAdminPorts"
    effect    = "Allow"
    actions   = ["ec2:RevokeSecurityGroupIngress"]
    resources = ["arn:aws:ec2:${local.region}:${local.account_id}:security-group/*"]
  }

  # Alerts, and failed events (the function's dead-letter target).
  statement {
    sid       = "SecurityAlerts"
    effect    = "Allow"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerts.arn]
  }
}

resource "aws_iam_role_policy" "remediation" {
  name   = "remediation"
  role   = aws_iam_role.remediation.id
  policy = data.aws_iam_policy_document.remediation.json
}

# ---------- Remediation Lambda ----------

resource "aws_cloudwatch_log_group" "remediation" {
  #checkov:skip=CKV_AWS_158: A customer-managed KMS key costs money; CloudWatch already encrypts logs
  #checkov:skip=CKV_AWS_338: Keeping logs a year costs money; 14 days is enough for a learning project
  name              = "/aws/lambda/${local.remediation_name}"
  retention_in_days = 14
}

resource "aws_lambda_function" "remediation" {
  #checkov:skip=CKV_AWS_117: A VPC would need a NAT gateway or VPC endpoints, which cost money
  #checkov:skip=CKV_AWS_115: New accounts have a total limit of 10, and AWS refuses reserved concurrency below that
  #checkov:skip=CKV_AWS_272: Lambda code signing does not support container images
  #checkov:skip=CKV_AWS_173: The variables hold no secrets, and Lambda encrypts them with an AWS-managed key
  function_name = local.remediation_name
  role          = aws_iam_role.remediation.arn
  package_type  = "Image"
  image_uri     = "${var.ecr_repository_url}:${var.image_tag}"
  architectures = ["x86_64"]
  memory_size   = 256
  timeout       = 60

  # Same image as the API, different entry point.
  image_config {
    command = ["security.remediation.handler"]
  }

  tracing_config {
    mode = "Active"
  }

  # AWS_REGION is set by Lambda itself.
  environment {
    variables = {
      SNS_TOPIC_ARN = aws_sns_topic.alerts.arn
    }
  }

  # If an event still fails after Lambda's retries, it is emailed through the alerts topic.
  dead_letter_config {
    target_arn = aws_sns_topic.alerts.arn
  }

  depends_on = [
    aws_cloudwatch_log_group.remediation,
    aws_iam_role_policy_attachment.basic_execution,
    aws_iam_role_policy_attachment.xray,
    aws_iam_role_policy.remediation,
  ]
}

# ---------- EventBridge rules: risky API calls recorded by CloudTrail ----------
# Root ConsoleLogin events are delivered only in us-east-1, so that rule (and a copy
# of this function, or a cross-region event bus) would have to live there. Not added.

resource "aws_cloudwatch_event_rule" "s3_public" {
  name        = "cloudvault-${var.env}-s3-public-change"
  description = "Bucket ACL, bucket policy or Block Public Access changes"

  event_pattern = jsonencode({
    source        = ["aws.s3"]
    "detail-type" = ["AWS API Call via CloudTrail"]
    detail = {
      eventSource = ["s3.amazonaws.com"]
      eventName   = ["PutBucketAcl", "PutBucketPolicy", "DeletePublicAccessBlock"]
    }
  })
}

resource "aws_cloudwatch_event_rule" "sg_ingress" {
  name        = "cloudvault-${var.env}-sg-ingress"
  description = "New inbound security group rules"

  event_pattern = jsonencode({
    source        = ["aws.ec2"]
    "detail-type" = ["AWS API Call via CloudTrail"]
    detail = {
      eventSource = ["ec2.amazonaws.com"]
      eventName   = ["AuthorizeSecurityGroupIngress"]
    }
  })
}

resource "aws_cloudwatch_event_target" "s3_public" {
  rule = aws_cloudwatch_event_rule.s3_public.name
  arn  = aws_lambda_function.remediation.arn

  retry_policy {
    maximum_event_age_in_seconds = 3600
    maximum_retry_attempts       = 3
  }
}

resource "aws_cloudwatch_event_target" "sg_ingress" {
  rule = aws_cloudwatch_event_rule.sg_ingress.name
  arn  = aws_lambda_function.remediation.arn

  retry_policy {
    maximum_event_age_in_seconds = 3600
    maximum_retry_attempts       = 3
  }
}

resource "aws_lambda_permission" "s3_public" {
  statement_id  = "AllowS3PublicChangeRule"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.remediation.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.s3_public.arn
}

resource "aws_lambda_permission" "sg_ingress" {
  statement_id  = "AllowSgIngressRule"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.remediation.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.sg_ingress.arn
}
