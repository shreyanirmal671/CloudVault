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

variable "notification_email" {
  description = "Email for security alerts and CloudWatch alarms (download emails go to each file owner instead). Set by the GitHub variable NOTIFICATION_EMAIL (TF_VAR_notification_email), so the address never sits in the repo."
  type        = string
  default     = ""
}
