# 6 standard alarms and 1 dashboard: inside the CloudWatch free allowance
# (10 alarms and 3 dashboards), together with the EC2 idle-stop alarm.

data "aws_region" "current" {}

locals {
  name   = "cloudvault-${var.env}"
  region = data.aws_region.current.region

  lambda_functions = {
    api         = var.api_function_name
    worker      = var.worker_function_name
    remediation = var.remediation_function_name
  }
}

# ---------- Alarms: email on trouble, and again when it is fixed ----------

resource "aws_cloudwatch_metric_alarm" "lambda_errors" {
  for_each = local.lambda_functions

  alarm_name          = "${local.name}-${each.key}-errors"
  alarm_description   = "The ${each.key} Lambda function failed at least once in 5 minutes"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  statistic           = "Sum"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  period              = 300
  evaluation_periods  = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = [var.alerts_topic_arn]
  ok_actions          = [var.alerts_topic_arn]

  dimensions = {
    FunctionName = each.value
  }
}

resource "aws_cloudwatch_metric_alarm" "api_5xx" {
  alarm_name          = "${local.name}-api-5xx"
  alarm_description   = "The HTTP API returned at least one 5xx error in 5 minutes"
  namespace           = "AWS/ApiGateway"
  metric_name         = "5xx"
  statistic           = "Sum"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  period              = 300
  evaluation_periods  = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = [var.alerts_topic_arn]
  ok_actions          = [var.alerts_topic_arn]

  dimensions = {
    ApiId = var.http_api_id
    Stage = "$default"
  }
}

resource "aws_cloudwatch_metric_alarm" "api_slow" {
  alarm_name          = "${local.name}-api-p95-duration"
  alarm_description   = "95% of API Lambda calls should finish within 5 seconds"
  namespace           = "AWS/Lambda"
  metric_name         = "Duration"
  extended_statistic  = "p95"
  comparison_operator = "GreaterThanThreshold"
  threshold           = 5000
  period              = 300
  evaluation_periods  = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = [var.alerts_topic_arn]
  ok_actions          = [var.alerts_topic_arn]

  dimensions = {
    FunctionName = var.api_function_name
  }
}

resource "aws_cloudwatch_metric_alarm" "dlq_messages" {
  alarm_name          = "${local.name}-upload-dlq-not-empty"
  alarm_description   = "Uploads the worker could not process are waiting in the dead-letter queue"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  statistic           = "Maximum"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  period              = 300
  evaluation_periods  = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = [var.alerts_topic_arn]
  ok_actions          = [var.alerts_topic_arn]

  dimensions = {
    QueueName = var.dlq_name
  }
}

# ---------- Dashboard ----------

locals {
  api_dims = ["ApiId", var.http_api_id, "Stage", "$default"]

  alarm_arns = concat(
    [for alarm in aws_cloudwatch_metric_alarm.lambda_errors : alarm.arn],
    [
      aws_cloudwatch_metric_alarm.api_5xx.arn,
      aws_cloudwatch_metric_alarm.api_slow.arn,
      aws_cloudwatch_metric_alarm.dlq_messages.arn,
    ],
  )

  # One line per function for a Lambda metric.
  lambda_lines = {
    for metric, stat in { Invocations = "Sum", Errors = "Sum", Duration = "p95" } : metric => [
      for key, fn in local.lambda_functions :
      ["AWS/Lambda", metric, "FunctionName", fn, { stat = stat, label = key }]
    ]
  }
}

resource "aws_cloudwatch_dashboard" "main" {
  dashboard_name = local.name

  dashboard_body = jsonencode({
    widgets = [
      {
        type = "metric", x = 0, y = 0, width = 12, height = 6
        properties = {
          title  = "API requests and errors"
          region = local.region
          view   = "timeSeries"
          period = 300
          stat   = "Sum"
          metrics = [
            concat(["AWS/ApiGateway", "Count"], local.api_dims, [{ label = "requests" }]),
            concat(["AWS/ApiGateway", "4xx"], local.api_dims, [{ label = "4xx" }]),
            concat(["AWS/ApiGateway", "5xx"], local.api_dims, [{ label = "5xx" }]),
          ]
        }
      },
      {
        type = "metric", x = 12, y = 0, width = 12, height = 6
        properties = {
          title  = "API latency (ms)"
          region = local.region
          view   = "timeSeries"
          period = 300
          metrics = [
            concat(["AWS/ApiGateway", "Latency"], local.api_dims, [{ stat = "p50", label = "p50" }]),
            concat(["AWS/ApiGateway", "Latency"], local.api_dims, [{ stat = "p95", label = "p95" }]),
          ]
        }
      },
      {
        type = "metric", x = 0, y = 6, width = 8, height = 6
        properties = {
          title   = "Lambda invocations"
          region  = local.region
          view    = "timeSeries"
          period  = 300
          metrics = local.lambda_lines["Invocations"]
        }
      },
      {
        type = "metric", x = 8, y = 6, width = 8, height = 6
        properties = {
          title   = "Lambda errors"
          region  = local.region
          view    = "timeSeries"
          period  = 300
          metrics = local.lambda_lines["Errors"]
        }
      },
      {
        type = "metric", x = 16, y = 6, width = 8, height = 6
        properties = {
          title   = "Lambda duration p95 (ms)"
          region  = local.region
          view    = "timeSeries"
          period  = 300
          metrics = local.lambda_lines["Duration"]
        }
      },
      {
        type = "metric", x = 0, y = 12, width = 12, height = 6
        properties = {
          title  = "Upload dead-letter queue"
          region = local.region
          view   = "timeSeries"
          period = 300
          metrics = [
            ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", var.dlq_name, { stat = "Maximum", label = "messages waiting" }],
          ]
        }
      },
      {
        type = "alarm", x = 12, y = 12, width = 12, height = 6
        properties = {
          title  = "Alarm status"
          alarms = local.alarm_arns
        }
      },
    ]
  })
}
