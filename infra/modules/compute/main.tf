data "aws_region" "current" {}

# Latest Ubuntu 24.04 image, published by Canonical in a public SSM parameter.
data "aws_ssm_parameter" "ubuntu" {
  name = "/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id"
}

locals {
  name = "cloudvault-${var.env}-k3s"
}

# ---------- Security group: nothing comes in; only web traffic goes out ----------

resource "aws_security_group" "k3s" {
  name        = local.name
  description = "k3s server: no inbound, outbound HTTP/HTTPS only"
  vpc_id      = var.vpc_id

  tags = {
    Name = local.name
  }
}

resource "aws_vpc_security_group_egress_rule" "https" {
  security_group_id = aws_security_group.k3s.id
  description       = "HTTPS: SSM, ECR, k3s download, packages"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_egress_rule" "http" {
  security_group_id = aws_security_group.k3s.id
  description       = "HTTP: Ubuntu package mirrors"
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
  cidr_ipv4         = "0.0.0.0/0"
}

# ---------- IAM: log in through SSM and pull images from ECR, nothing else ----------

data "aws_iam_policy_document" "assume_role" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "k3s" {
  name               = "${local.name}-role"
  assume_role_policy = data.aws_iam_policy_document.assume_role.json
}

resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.k3s.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_role_policy_attachment" "ecr_read" {
  role       = aws_iam_role.k3s.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryReadOnly"
}

# The backend pods use this role through the metadata service (hop limit 2),
# so it gets exactly the API's data permissions.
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
  role   = aws_iam_role.k3s.id
  policy = data.aws_iam_policy_document.data_access.json
}

resource "aws_iam_instance_profile" "k3s" {
  name = local.name
  role = aws_iam_role.k3s.name
}

# ---------- The server ----------

resource "aws_instance" "k3s" {
  #checkov:skip=CKV_AWS_126: Detailed (1-minute) monitoring costs money; 5-minute basic monitoring is enough
  #checkov:skip=CKV_AWS_88: Needs a public IP to reach the internet without a NAT gateway; no inbound rules allow anything in
  ami                         = data.aws_ssm_parameter.ubuntu.insecure_value
  instance_type               = var.instance_type
  subnet_id                   = var.subnet_id
  vpc_security_group_ids      = [aws_security_group.k3s.id]
  iam_instance_profile        = aws_iam_instance_profile.k3s.name
  associate_public_ip_address = true
  ebs_optimized               = true
  monitoring                  = false

  # No key pair and no SSH: log in with Session Manager (SSM) instead.

  # "standard" never bills for extra CPU; the server just slows down if it runs
  # out of CPU credits. (t3 defaults to "unlimited", which can cost extra.)
  credit_specification {
    cpu_credits = "standard"
  }

  root_block_device {
    volume_type           = "gp3"
    volume_size           = 20
    encrypted             = true
    delete_on_termination = true
  }

  # IMDSv2 only. Hop limit 2 so containers on the server can reach the metadata service.
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
  }

  tags = {
    Name = local.name
  }

  lifecycle {
    # ami: Canonical publishes a new image every few weeks; don't replace the server each time.
    # associate_public_ip_address: the instance is stopped by hand (or by the idle alarm) to
    # save credits, and a stopped instance has no public IP, so AWS reports false. Without
    # this, Terraform would replace the server on every apply while it is stopped.
    ignore_changes = [ami, associate_public_ip_address]
  }
}

# ---------- Credit protector: stop the server after about an hour of idling ----------

resource "aws_cloudwatch_metric_alarm" "idle_stop" {
  alarm_name          = "${local.name}-idle-stop"
  alarm_description   = "Stops the k3s server when average CPU stays under 10% for 1 hour"
  namespace           = "AWS/EC2"
  metric_name         = "CPUUtilization"
  statistic           = "Average"
  comparison_operator = "LessThanThreshold"
  threshold           = 10
  period              = 600
  evaluation_periods  = 6
  alarm_actions       = ["arn:aws:automate:${data.aws_region.current.region}:ec2:stop"]

  dimensions = {
    InstanceId = aws_instance.k3s.id
  }
}
