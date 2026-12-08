variable "aws_region" {
  description = "AWS region to deploy to."
  type        = string
  default     = "eu-west-3"
}

variable "project_name" {
  description = "Prefix used to name every resource."
  type        = string
  default     = "url-shortener"
}

variable "use_localstack" {
  description = "Deploy to LocalStack instead of a real AWS account."
  type        = bool
  default     = false
}

variable "localstack_endpoint" {
  description = "LocalStack edge endpoint, used only when use_localstack is true."
  type        = string
  default     = "http://localhost:4566"
}

variable "log_retention_days" {
  description = "Retention of the Lambda and API Gateway log groups."
  type        = number
  default     = 14
}
