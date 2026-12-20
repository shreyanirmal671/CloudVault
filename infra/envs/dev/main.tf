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

module "api" {
  source = "../../modules/api"

  env        = var.env
  bucket_arn = module.storage.bucket_arn
  table_arn  = module.database.table_arn
}
