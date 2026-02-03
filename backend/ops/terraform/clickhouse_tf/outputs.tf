output "public_ip" {
  value = aws_eip.clickhouse.public_ip
}

output "fixed_private_ip" {
  value = var.fixed_private_ip
}

output "instance_id" {
  value = aws_instance.clickhouse.id
}

output "data_volume_id" {
  value = aws_ebs_volume.data.id
}
