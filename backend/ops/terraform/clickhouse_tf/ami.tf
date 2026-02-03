data "aws_ami" "ubuntu_2204" {
  most_recent = true
  owners      = ["099720109477"] # Canonical

  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd/ubuntu-jammy-22.04-amd64-server-*"]
  }

  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }
}

variable "ami_id" {
  type    = string
  default = ""
}

locals {
  resolved_ami_id = var.ami_id != "" ? var.ami_id : data.aws_ami.ubuntu_2204.id
}

# Patch aws_instance to use resolved AMI (Terraform doesn’t allow referencing locals inside the same block easily without editing)
# So: in main.tf, set ami = local.resolved_ami_id (replace var.ami_id)
