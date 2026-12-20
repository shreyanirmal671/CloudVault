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

variable "bucket_name" {
  description = "Name of the uploads bucket whose new objects are processed."
  type        = string
}

variable "bucket_arn" {
  description = "ARN of the uploads bucket."
  type        = string
}

variable "table_name" {
  description = "Name of the DynamoDB table holding the file records."
  type        = string
}

variable "table_arn" {
  description = "ARN of the DynamoDB table."
  type        = string
}

variable "notification_email" {
  description = "Email address that receives download notifications. Empty means no subscription."
  type        = string
  default     = ""
}
