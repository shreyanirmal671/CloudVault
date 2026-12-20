variable "allowed_subjects" {
  description = "Patterns the GitHub OIDC token subject (sub) must match to use the role, for example repo:owner@123/name@456:*."
  type        = list(string)
}
