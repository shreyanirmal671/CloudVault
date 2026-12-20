resource "aws_dynamodb_table" "main" {
  #checkov:skip=CKV_AWS_28: Point-in-time recovery costs extra; dev data is test data
  #checkov:skip=CKV_AWS_119: A customer-managed KMS key costs money; DynamoDB already encrypts with an AWS-owned key
  name         = "cloudvault-${var.env}"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "PK"
  range_key    = "SK"

  deletion_protection_enabled = var.deletion_protection

  attribute {
    name = "PK"
    type = "S"
  }

  attribute {
    name = "SK"
    type = "S"
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }

  # Off on purpose: backups cost extra and this is a learning project.
  point_in_time_recovery {
    enabled = false
  }
}
