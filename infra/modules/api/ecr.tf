# Same rule for every repository: keep the newest 10 images, delete older ones.
locals {
  ecr_lifecycle_policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Keep only the last 10 images"
        selection = {
          tagStatus   = "any"
          countType   = "imageCountMoreThan"
          countNumber = 10
        }
        action = {
          type = "expire"
        }
      }
    ]
  })
}

resource "aws_ecr_repository" "backend" {
  #checkov:skip=CKV_AWS_51: Dev re-pushes the same tag (v1) while learning; switch to IMMUTABLE once CI tags images by commit
  #checkov:skip=CKV_AWS_136: A customer-managed KMS key costs money; ECR already encrypts images with AES-256
  name         = "cloudvault-backend"
  force_delete = true

  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "backend" {
  repository = aws_ecr_repository.backend.name
  policy     = local.ecr_lifecycle_policy
}

# nginx image with the built React app, for the k3s track.
resource "aws_ecr_repository" "frontend" {
  #checkov:skip=CKV_AWS_51: Kept like the backend repository; switch both to IMMUTABLE together
  #checkov:skip=CKV_AWS_136: A customer-managed KMS key costs money; ECR already encrypts images with AES-256
  name         = "cloudvault-frontend"
  force_delete = true

  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "frontend" {
  repository = aws_ecr_repository.frontend.name
  policy     = local.ecr_lifecycle_policy
}
