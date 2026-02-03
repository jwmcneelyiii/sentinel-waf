variable "aws_region" {
  type = string
}

variable "name_prefix" {
  type    = string
  default = "sentinelwaf-clickhouse"
}

variable "vpc_id" {
  type = string
}

variable "subnet_id" {
  type = string
}

# EC2 keypair NAME (not filename)
variable "key_name" {
  type    = string
  default = "sw-dev-access"
}

variable "instance_type" {
  type    = string
  default = "t3.large"
}

variable "sg_name_clickhouse" {
  type    = string
  default = "clickhouse-python-to-clickhouseserver"
}

variable "sg_name_ssh" {
  type    = string
  default = "ssh-home-to-devaccess"
}

variable "fixed_private_ip" {
  type    = string
  default = "172.31.32.250"
}

variable "data_volume_size_gb" {
  type    = number
  default = 200
}

variable "data_volume_type" {
  type    = string
  default = "gp3"
}
