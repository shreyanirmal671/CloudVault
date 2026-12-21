variable "env" {
  description = "Environment name, used in resource names (for example dev or prod)."
  type        = string
}

variable "vpc_id" {
  description = "VPC the server and its security group live in."
  type        = string
}

variable "subnet_id" {
  description = "Public subnet for the server."
  type        = string
}

variable "instance_type" {
  description = "EC2 size. t3.small (2 vCPU, 2 GB) is Free plan eligible and enough for k3s."
  type        = string
  default     = "t3.small"
}

variable "bucket_arn" {
  description = "ARN of the uploads bucket the backend pods may read and write."
  type        = string
}

variable "table_arn" {
  description = "ARN of the DynamoDB table the backend pods may read and write."
  type        = string
}

variable "sns_topic_arn" {
  description = "SNS topic the backend pods publish download notifications to."
  type        = string
}

variable "user_pool_arn" {
  description = "Cognito user pool the backend looks up a file owner's email in."
  type        = string
}
