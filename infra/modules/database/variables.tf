variable "env" {
  description = "Environment name, used in the table name (for example dev or prod)."
  type        = string
}

variable "deletion_protection" {
  description = "If true, AWS refuses to delete the table until this is switched off."
  type        = bool
  default     = false
}
