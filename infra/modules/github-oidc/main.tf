data "aws_caller_identity" "current" {}

locals {
  account_id = data.aws_caller_identity.current.account_id
}

# Tells AWS to trust login tokens issued by GitHub Actions.
resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

# Who may use the role: only workflows whose token subject matches var.allowed_subjects.
data "aws_iam_policy_document" "assume_role" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringLike"
      variable = "token.actions.githubusercontent.com:sub"
      values   = var.allowed_subjects
    }
  }
}

resource "aws_iam_role" "github_actions" {
  name                 = "cloudvault-github-actions"
  assume_role_policy   = data.aws_iam_policy_document.assume_role.json
  max_session_duration = 3600
}

# Almost everything except IAM, so Terraform can manage the project's resources.
resource "aws_iam_role_policy_attachment" "power_user" {
  role       = aws_iam_role.github_actions.name
  policy_arn = "arn:aws:iam::aws:policy/PowerUserAccess"
}

# The IAM part PowerUserAccess leaves out, limited to this project's names.
data "aws_iam_policy_document" "iam_for_cloudvault" {
  #checkov:skip=CKV_AWS_356: Only read-only iam:Get*/List* use "*"; Terraform must read the OIDC provider and AWS managed policies
  #checkov:skip=CKV2_AWS_40: iam:* is limited to roles, policies and instance profiles named cloudvault-*, so CI can manage this project's
  statement {
    sid     = "ManageCloudvaultRolesAndPolicies"
    effect  = "Allow"
    actions = ["iam:*"]
    resources = [
      "arn:aws:iam::${local.account_id}:role/cloudvault-*",
      "arn:aws:iam::${local.account_id}:policy/cloudvault-*",
      "arn:aws:iam::${local.account_id}:instance-profile/cloudvault-*",
    ]
  }

  statement {
    sid       = "PassCloudvaultRoles"
    effect    = "Allow"
    actions   = ["iam:PassRole"]
    resources = ["arn:aws:iam::${local.account_id}:role/cloudvault-*"]
  }

  statement {
    sid       = "ReadIam"
    effect    = "Allow"
    actions   = ["iam:Get*", "iam:List*"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "iam_for_cloudvault" {
  name   = "iam-for-cloudvault"
  role   = aws_iam_role.github_actions.id
  policy = data.aws_iam_policy_document.iam_for_cloudvault.json
}
