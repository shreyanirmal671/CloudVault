# Manual deploys: no Git repository is connected; scripts/deploy-frontend.ps1 uploads a zip.
resource "aws_amplify_app" "web" {
  name     = "cloudvault-${var.env}-web"
  platform = "WEB"

  # Single-page app: any path that is not a real file (no known file extension)
  # gets index.html, so React Router can handle it and a page refresh still works.
  custom_rule {
    source = "</^[^.]+$|\\.(?!(css|gif|ico|jpg|jpeg|js|json|png|svg|txt|webp|woff|woff2|ttf|map)$)([^.]+$)/>"
    target = "/index.html"
    status = "200"
  }
}

resource "aws_amplify_branch" "main" {
  app_id      = aws_amplify_app.web.id
  branch_name = "main"
  stage       = "PRODUCTION"
}
