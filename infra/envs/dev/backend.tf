terraform {
  backend "s3" {
    bucket       = "cloudvault-tfstate-965480031022"
    key          = "dev/terraform.tfstate"
    region       = "ap-southeast-2"
    encrypt      = true
    use_lockfile = true
  }
}
