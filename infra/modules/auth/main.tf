data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

resource "aws_cognito_user_pool" "main" {
  name = "cloudvault-${var.env}"

  # People sign in with their email address; no separate username.
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]

  # Anyone may create an account from the sign-in page.
  admin_create_user_config {
    allow_admin_create_user_only = false
  }

  deletion_protection = "INACTIVE"
}

resource "aws_cognito_user_pool_client" "web" {
  name         = "cloudvault-web"
  user_pool_id = aws_cognito_user_pool.main.id

  # Public client: the React app runs in the browser and cannot keep a secret.
  generate_secret = false

  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "email"]
  supported_identity_providers         = ["COGNITO"]

  callback_urls = var.callback_urls
  logout_urls   = var.logout_urls
}

resource "aws_cognito_user_pool_domain" "main" {
  domain       = "cloudvault-${var.env}-${data.aws_caller_identity.current.account_id}"
  user_pool_id = aws_cognito_user_pool.main.id

  # 1 = classic hosted UI, which needs no branding resource.
  managed_login_version = 1
}
