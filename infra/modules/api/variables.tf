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
