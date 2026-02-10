# cluster.tf

locals {
  # Cluster name follows your "pipe" terminology (dev/stg/prd)
  ingest_cluster_name = "ingest-${var.pipe}"
}

resource "aws_ecs_cluster" "ingest" {
  name = local.ingest_cluster_name

  setting {
    name  = "containerInsights"
    value = "disabled"
  }

  tags = {
    project = "sentinelwaf"
    stack   = "ingest_infra"
    pipe    = var.pipe
  }
}

output "ecs_cluster_name" {
  value = aws_ecs_cluster.ingest.name
}

output "ecs_cluster_arn" {
  value = aws_ecs_cluster.ingest.arn
}
