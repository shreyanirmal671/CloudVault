output "instance_id" {
  description = "ID of the k3s server (use it with SSM Session Manager)."
  value       = aws_instance.k3s.id
}

output "public_ip" {
  description = "Public IP of the k3s server at the last apply. It changes after every stop and start."
  value       = aws_instance.k3s.public_ip
}

output "security_group_id" {
  description = "ID of the k3s server's security group."
  value       = aws_security_group.k3s.id
}

output "role_name" {
  description = "Name of the k3s server's IAM role."
  value       = aws_iam_role.k3s.name
}
