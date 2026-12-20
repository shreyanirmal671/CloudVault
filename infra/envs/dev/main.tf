module "storage" {
  source = "../../modules/storage"

  env                  = var.env
  cors_allowed_origins = var.cors_allowed_origins
  force_destroy        = var.force_destroy
}
