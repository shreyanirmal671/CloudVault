# ---------- Download notifications: API -> SNS -> each file owner's email ----------
#
# One topic for everyone. There are no subscriptions in Terraform: when a user
# shares a file, the backend subscribes that user's own (verified) sign-in email
# with a filter policy on the "owner_id" message attribute, so each person only
# gets the emails about their own files. AWS sends them a confirmation email first.

resource "aws_sns_topic" "downloads" {
  name = "cloudvault-${var.env}-downloads"

  # AWS-managed key: free, unlike a customer-managed KMS key.
  kms_master_key_id = "alias/aws/sns"
}
