variable "env" {
  description = "Environment name, used in the bucket name (for example dev or prod)."
  type        = string
}

variable "cors_allowed_origins" {
  description = "Web origins allowed to upload to and download from the bucket from a browser."
  type        = list(string)
}

variable "force_destroy" {
  description = "If true, terraform destroy also deletes every object and version in the bucket."
  type        = bool
  default     = false
}
