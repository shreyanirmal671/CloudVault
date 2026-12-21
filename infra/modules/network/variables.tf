variable "env" {
  description = "Environment name, used in resource names (for example dev or prod)."
  type        = string
}

variable "availability_zone_ids" {
  description = "Zone IDs to use, one subnet of each tier per zone (for example apse2-az1)."
  type        = list(string)

  validation {
    condition     = length(var.availability_zone_ids) == 2
    error_message = "Give exactly 2 zone IDs, one per public/private subnet pair."
  }
}

variable "vpc_cidr" {
  description = "IP range of the VPC."
  type        = string
  default     = "10.0.0.0/16"
}

variable "public_subnet_cidrs" {
  description = "IP ranges of the public subnets, one per availability zone."
  type        = list(string)
  default     = ["10.0.1.0/24", "10.0.2.0/24"]
}

variable "private_subnet_cidrs" {
  description = "IP ranges of the private subnets, one per availability zone."
  type        = list(string)
  default     = ["10.0.11.0/24", "10.0.12.0/24"]
}
