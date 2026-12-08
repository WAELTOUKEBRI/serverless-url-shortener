output "base_url" {
  description = "Base URL of the API (LocalStack-aware)."
  value = (
    var.use_localstack
    ? "http://${aws_api_gateway_rest_api.api.id}.execute-api.localhost.localstack.cloud:4566/${aws_api_gateway_stage.api.stage_name}"
    : aws_api_gateway_stage.api.invoke_url
  )
}

output "table_name" {
  description = "DynamoDB table holding the short links."
  value       = aws_dynamodb_table.links.name
}

output "function_name" {
  description = "Name of the Lambda function."
  value       = aws_lambda_function.api.function_name
}
