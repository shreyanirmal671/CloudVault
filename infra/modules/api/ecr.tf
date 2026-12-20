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

  policy = jsonencode({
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
