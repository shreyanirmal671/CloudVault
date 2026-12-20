variable "env" {
  description = "Environment name, used in resource names (for example dev or prod)."
  type        = string
}

variable "callback_urls" {
  description = "Where Cognito may send the user back after sign-in."
  type        = list(string)
}

variable "logout_urls" {
  description = "Where Cognito may send the user back after sign-out."
  type        = list(string)
}
