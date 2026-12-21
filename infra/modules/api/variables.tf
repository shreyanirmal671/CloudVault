variable "env" {
  description = "Environment name, used in resource names (for example dev or prod)."
  type        = string
}

variable "bucket_arn" {
  description = "ARN of the uploads bucket the API may read and write."
  type        = string
}

variable "table_arn" {
  description = "ARN of the DynamoDB table the API may read and write."
  type        = string
}

variable "image_tag" {
  description = "Tag of the backend image in ECR that the Lambda runs."
  type        = string
  default     = "v1"
}

variable "cognito_user_pool_id" {
  description = "Cognito user pool that issues the access tokens."
  type        = string
}

variable "cognito_client_id" {
  description = "Cognito app client the tokens must be issued for."
  type        = string
}

variable "bucket_name" {
  description = "Name of the uploads bucket."
  type        = string
}

variable "table_name" {
  description = "Name of the DynamoDB table."
  type        = string
}

variable "cors_origins" {
  description = "Web origins allowed to call the API from a browser."
  type        = list(string)
}

variable "sns_topic_arn" {
  description = "SNS topic the API publishes download notifications to."
  type        = string
}

variable "user_pool_arn" {
  description = "Cognito user pool the backend looks up a file owner's email in."
  type        = string
}
