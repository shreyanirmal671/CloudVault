output "app_id" {
  description = "ID of the Amplify app."
  value       = aws_amplify_app.web.id
}

output "branch_name" {
  description = "Name of the Amplify branch that serves the site."
  value       = aws_amplify_branch.main.branch_name
}

output "frontend_url" {
  description = "Public https address of the site, without a trailing slash."
  value       = "https://${aws_amplify_branch.main.branch_name}.${aws_amplify_app.web.default_domain}"
}
