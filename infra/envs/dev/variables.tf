variable "region" {
  description = "AWS region for every resource."
  type        = string
  default     = "ap-southeast-2"
}

variable "env" {
  description = "Environment name."
  type        = string
  default     = "dev"
}

variable "cors_allowed_origins" {
  description = "Web origins allowed to talk to the uploads bucket from a browser."
  type        = list(string)
  default     = ["http://localhost:3000", "http://localhost:5173"]
}

variable "image_tag" {
  description = "Tag of the backend image in ECR that the Lambda runs. The deploy workflow passes the commit SHA."
  type        = string
  default     = "v1"
}

variable "force_destroy" {
  description = "Let terraform destroy empty the uploads bucket. Fine for dev, never for prod."
  type        = bool
  default     = true
}
