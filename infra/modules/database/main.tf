resource "aws_dynamodb_table" "main" {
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
