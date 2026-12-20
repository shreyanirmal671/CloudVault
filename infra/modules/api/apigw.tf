resource "aws_apigatewayv2_api" "api" {
  name          = "cloudvault-${var.env}-api"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_integration" "lambda" {
  api_id                 = aws_apigatewayv2_api.api.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.api.invoke_arn
  payload_format_version = "2.0"
}

# Every path and method goes to the one Lambda; FastAPI does the routing.
resource "aws_apigatewayv2_route" "proxy" {
  #checkov:skip=CKV_AWS_309: The app checks Cognito tokens itself, and share links must work without signing in
  api_id    = aws_apigatewayv2_api.api.id
  route_key = "ANY /{proxy+}"
  target    = "integrations/${aws_apigatewayv2_integration.lambda.id}"
}

# One line per request (who, what, status, how long) for troubleshooting.
resource "aws_cloudwatch_log_group" "api_access" {
  #checkov:skip=CKV_AWS_158: A customer-managed KMS key costs money; CloudWatch already encrypts logs
  #checkov:skip=CKV_AWS_338: Keeping logs a year costs money; 14 days is enough for a learning project
  name              = "/aws/apigateway/cloudvault-${var.env}-api"
  retention_in_days = 14
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.api.id
  name        = "$default"
  auto_deploy = true

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.api_access.arn
    format = jsonencode({
      requestId      = "$context.requestId"
      ip             = "$context.identity.sourceIp"
      requestTime    = "$context.requestTime"
      httpMethod     = "$context.httpMethod"
      routeKey       = "$context.routeKey"
      status         = "$context.status"
      responseLength = "$context.responseLength"
      latencyMs      = "$context.responseLatency"
      errorMessage   = "$context.integrationErrorMessage"
    })
  }
}

# Lets this API (and only this API) call the function.
resource "aws_lambda_permission" "apigw" {
  statement_id  = "AllowApiGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.api.execution_arn}/*/*"
}
