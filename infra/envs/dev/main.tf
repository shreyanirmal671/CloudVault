# The frontend module depends on nothing else, so the other modules can use
# its address without creating a dependency cycle.
module "frontend" {
  source = "../../modules/frontend"

  env = var.env
}

module "storage" {
  source = "../../modules/storage"

  env                  = var.env
  cors_allowed_origins = concat(var.cors_allowed_origins, [module.frontend.frontend_url])
  force_destroy        = var.force_destroy
}

module "database" {
  source = "../../modules/database"

  env                 = var.env
  deletion_protection = false
}

module "auth" {
  source = "../../modules/auth"

  env           = var.env
  callback_urls = ["http://localhost:3000/", "${module.frontend.frontend_url}/"]
  logout_urls   = ["http://localhost:3000/", "${module.frontend.frontend_url}/"]
}

module "api" {
  source = "../../modules/api"

  env        = var.env
  image_tag  = var.image_tag
  bucket_arn = module.storage.bucket_arn
  table_arn  = module.database.table_arn

  bucket_name          = module.storage.bucket_name
  table_name           = module.database.table_name
  cognito_user_pool_id = module.auth.user_pool_id
  cognito_client_id    = module.auth.client_id
  cors_origins         = ["http://localhost:3000", module.frontend.frontend_url]
  sns_topic_arn        = module.events.downloads_topic_arn
  user_pool_arn        = module.auth.user_pool_arn
}

module "events" {
  source = "../../modules/events"

  env                = var.env
  image_tag          = var.image_tag
  ecr_repository_url = module.api.ecr_repository_url
  bucket_name        = module.storage.bucket_name
  bucket_arn         = module.storage.bucket_arn
  table_name         = module.database.table_name
  table_arn          = module.database.table_arn
}

module "security" {
  source = "../../modules/security"

  env                = var.env
  image_tag          = var.image_tag
  ecr_repository_url = module.api.ecr_repository_url
  notification_email = var.notification_email
}

module "monitoring" {
  source = "../../modules/monitoring"

  env                       = var.env
  api_function_name         = module.api.lambda_name
  worker_function_name      = module.events.worker_name
  remediation_function_name = module.security.remediation_function_name
  http_api_id               = module.api.api_id
  dlq_name                  = module.events.dlq_name
  alerts_topic_arn          = module.security.security_topic_arn
}

module "network" {
  source = "../../modules/network"

  env                   = var.env
  availability_zone_ids = ["apse2-az1", "apse2-az2"]
}

module "compute" {
  source = "../../modules/compute"

  env       = var.env
  vpc_id    = module.network.vpc_id
  subnet_id = module.network.public_subnet_ids[0]

  bucket_arn    = module.storage.bucket_arn
  table_arn     = module.database.table_arn
  sns_topic_arn = module.events.downloads_topic_arn
  user_pool_arn = module.auth.user_pool_arn

  # The CI role must be allowed to manage instance profiles before this
  # module creates one (see the github-oidc module).
  depends_on = [module.github_oidc]
}

module "github_oidc" {
  source = "../../modules/github-oidc"

  # GitHub's new subject format includes the owner and repository IDs
  # (owner@<id>/repo@<id>). The IDs stay the same even if the repo or the
  # account is renamed, so a renamed or re-created look-alike cannot match.
  allowed_subjects = ["repo:shreyanirmal671@236215836/CloudVault@1484660201:*"]
}
