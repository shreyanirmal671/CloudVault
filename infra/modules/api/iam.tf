# Who may use the role: only the Lambda service.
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

resource "aws_iam_role" "api" {
  name               = "cloudvault-${var.env}-api-role"
  assume_role_policy = data.aws_iam_policy_document.assume_role.json
}

# Lets the function write its logs to CloudWatch.
resource "aws_iam_role_policy_attachment" "basic_execution" {
  role       = aws_iam_role.api.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

# Lets the function send X-Ray traces.
resource "aws_iam_role_policy_attachment" "xray" {
  role       = aws_iam_role.api.name
  policy_arn = "arn:aws:iam::aws:policy/AWSXRayDaemonWriteAccess"
}

# What the role may do: only the exact actions the API code uses.
data "aws_iam_policy_document" "data_access" {
  statement {
    sid    = "UploadObjects"
    effect = "Allow"
    actions = [
      "s3:GetObject",
      "s3:PutObject",
      "s3:DeleteObject",
      "s3:PutObjectTagging",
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
      "dynamodb:PutItem",
      "dynamodb:UpdateItem",
      "dynamodb:DeleteItem",
      "dynamodb:Query",
      "dynamodb:BatchWriteItem",
    ]
    resources = [var.table_arn]
  }

  # Email the owner when someone downloads a shared file.
  statement {
    sid       = "DownloadNotifications"
    effect    = "Allow"
    actions   = ["sns:Publish"]
    resources = [var.sns_topic_arn]
  }

  # When a user shares a file, the backend subscribes their own email to the
  # topic, with a filter policy so they only get emails about their own files.
  statement {
    sid       = "FindOwnerSubscription"
    effect    = "Allow"
    actions   = ["sns:ListSubscriptionsByTopic"]
    resources = [var.sns_topic_arn]
  }

  statement {
    sid       = "SubscribeOwnerEmail"
    effect    = "Allow"
    actions   = ["sns:Subscribe"]
    resources = [var.sns_topic_arn]

    # Email only: the role cannot point the topic at a queue, URL or function.
    condition {
      test     = "StringEquals"
      variable = "sns:Protocol"
      values   = ["email"]
    }
  }

  # Look up the owner's email address by their Cognito "sub".
  statement {
    sid       = "FindOwnerEmail"
    effect    = "Allow"
    actions   = ["cognito-idp:ListUsers"]
    resources = [var.user_pool_arn]
  }
}

resource "aws_iam_role_policy" "data_access" {
  name   = "data-access"
  role   = aws_iam_role.api.id
  policy = data.aws_iam_policy_document.data_access.json
}
