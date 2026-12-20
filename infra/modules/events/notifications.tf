# ---------- Download notifications: API -> SNS -> owner's email ----------

resource "aws_sns_topic" "downloads" {
  name = "cloudvault-${var.env}-downloads"

  # AWS-managed key: free, unlike a customer-managed KMS key.
  kms_master_key_id = "alias/aws/sns"
}

# Created only when an email address is given. AWS sends a confirmation email
# first; nothing is delivered until the link in it is clicked.
resource "aws_sns_topic_subscription" "email" {
  count = var.notification_email == "" ? 0 : 1

  topic_arn = aws_sns_topic.downloads.arn
  protocol  = "email"
  endpoint  = var.notification_email
}
