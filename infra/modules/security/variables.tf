variable "env" {
  description = "Environment name, used in resource names (for example dev or prod)."
  type        = string
}

variable "image_tag" {
  description = "Tag of the backend image in ECR (the same image the API runs)."
  type        = string
}

variable "ecr_repository_url" {
  description = "URL of the ECR repository that holds the backend image."
  type        = string
}

variable "notification_email" {
  description = "Email address that receives security alerts. Empty means no subscription."
  type        = string
  default     = ""
}
