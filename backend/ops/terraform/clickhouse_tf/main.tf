data "aws_subnet" "selected" {
  id = var.subnet_id
}

data "aws_security_group" "sg_clickhouse" {
  vpc_id = var.vpc_id
  name   = var.sg_name_clickhouse
}

data "aws_security_group" "sg_ssh" {
  vpc_id = var.vpc_id
  name   = var.sg_name_ssh
}

locals {
  # Keep it simple: attach both SGs to both NICs.
  # (Later you can split “admin” vs “service” if you want.)
  sg_ids = [
    data.aws_security_group.sg_clickhouse.id,
    data.aws_security_group.sg_ssh.id
  ]

  # cloud-init: ensure ALL en* interfaces (ens5/ens6/etc) DHCP4 comes up at boot
  user_data = <<-EOF
    #cloud-config
    write_files:
      - path: /etc/netplan/99-sentinelwaf-eni.yaml
        owner: root:root
        permissions: '0600'
        content: |
          network:
            version: 2
            renderer: networkd
            ethernets:
              all-en:
                match:
                  name: "en*"
                dhcp4: true
                dhcp6: false
    runcmd:
      - [ bash, -lc, "netplan apply || true" ]
  EOF
}

resource "aws_instance" "clickhouse" {
  ami                    = local.resolved_ami_id
  instance_type          = var.instance_type
  subnet_id              = var.subnet_id
  vpc_security_group_ids = local.sg_ids
  key_name               = var.key_name
  user_data              = local.user_data

  root_block_device {
    volume_size = 64
    volume_type = "gp3"
    delete_on_termination = true
  }


  metadata_options {
    http_tokens = "required"
  }

  tags = {
    Name = "${var.name_prefix}-ec2"
  }
}

# Secondary ENI with fixed private IP
resource "aws_network_interface" "fixed" {
  subnet_id       = var.subnet_id
  security_groups = local.sg_ids
  private_ips     = [var.fixed_private_ip]

  tags = {
    Name = "${var.name_prefix}-eni-fixed"
  }
}

resource "aws_network_interface_attachment" "fixed_attach" {
  instance_id          = aws_instance.clickhouse.id
  network_interface_id = aws_network_interface.fixed.id
  device_index         = 1
}

# Elastic IP for stable public SSH
resource "aws_eip" "clickhouse" {
  domain = "vpc"
  tags = {
    Name = "${var.name_prefix}-eip"
  }
}

resource "aws_eip_association" "clickhouse" {
  allocation_id = aws_eip.clickhouse.id
  instance_id   = aws_instance.clickhouse.id
}

# EBS data volume for ClickHouse data
resource "aws_ebs_volume" "data" {
  availability_zone = data.aws_subnet.selected.availability_zone
  size              = var.data_volume_size_gb
  type              = var.data_volume_type

  tags = {
    Name = "${var.name_prefix}-data"
  }
}

resource "aws_volume_attachment" "data_attach" {
  instance_id  = aws_instance.clickhouse.id
  volume_id    = aws_ebs_volume.data.id
  device_name  = "/dev/sdf"
  force_detach = true
}
