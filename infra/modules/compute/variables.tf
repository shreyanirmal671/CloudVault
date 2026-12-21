variable "env" {
  description = "Environment name, used in resource names (for example dev or prod)."
  type        = string
}

variable "vpc_id" {
  description = "VPC the server and its security group live in."
  type        = string
}

variable "subnet_id" {
  description = "Public subnet for the server."
  type        = string
}

variable "instance_type" {
  description = "EC2 size. t3.small (2 vCPU, 2 GB) is Free plan eligible and enough for k3s."
  type        = string
  default     = "t3.small"
}
