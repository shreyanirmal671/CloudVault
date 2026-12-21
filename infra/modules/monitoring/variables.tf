variable "env" {
  description = "Environment name, used in resource names (for example dev or prod)."
  type        = string
}

variable "api_function_name" {
  description = "Name of the API Lambda function."
  type        = string
}

variable "worker_function_name" {
  description = "Name of the upload worker Lambda function."
  type        = string
}

variable "remediation_function_name" {
  description = "Name of the security remediation Lambda function."
  type        = string
}

variable "http_api_id" {
  description = "ID of the API Gateway HTTP API."
  type        = string
}

variable "dlq_name" {
  description = "Name of the upload dead-letter queue."
  type        = string
}

variable "alerts_topic_arn" {
  description = "SNS topic that receives alarm and recovery notifications."
  type        = string
}
