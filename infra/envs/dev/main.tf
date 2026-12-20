module "storage" {
  source = "../../modules/storage"

  env                  = var.env
  cors_allowed_origins = var.cors_allowed_origins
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
  callback_urls = ["http://localhost:3000/"]
  logout_urls   = ["http://localhost:3000/"]
}

module "api" {
  source = "../../modules/api"

  env        = var.env
  bucket_arn = module.storage.bucket_arn
  table_arn  = module.database.table_arn

  bucket_name          = module.storage.bucket_name
  table_name           = module.database.table_name
  cognito_user_pool_id = module.auth.user_pool_id
  cognito_client_id    = module.auth.client_id
  cors_origins         = ["http://localhost:3000"]
}
