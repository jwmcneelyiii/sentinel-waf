resource "aws_cloudwatch_log_group" "ingest_jobs" {
  name              = var.log_group_name
  retention_in_days = 30
}

resource "aws_ecs_task_definition" "tenant_run" {
  family                   = "ingest-tenant-run-${var.pipe}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = "512"
  memory                   = "1024"
  execution_role_arn = aws_iam_role.sentinelwaf_jobs_execution.arn
  task_role_arn      = aws_iam_role.sentinelwaf_jobs_task.arn


  container_definitions = jsonencode([
    {
      name      = "ingest"
      image     = var.ecr_image
      essential = true
      command   = ["python", "-m", "backend.jobs.tenant_run"]
      environment = [
        { name = "PIPE", value = var.pipe }
      ]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-region        = var.aws_region
          awslogs-group         = aws_cloudwatch_log_group.ingest_jobs.name
          awslogs-stream-prefix = "tenant_run"
        }
      }
    }
  ])
}

resource "aws_ecs_task_definition" "tenant_scheduler" {
  family                   = "ingest-tenant-scheduler-${var.pipe}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = "256"
  memory                   = "512"
  execution_role_arn       = aws_iam_role.sentinelwaf_jobs_execution.arn
  task_role_arn            = aws_iam_role.sentinelwaf_jobs_task.arn


  container_definitions = jsonencode([
    {
      name      = "ingest"
      image     = var.ecr_image
      essential = true
      command   = ["python", "-m", "backend.jobs.tenant_scheduler"]
      environment = [
        { name = "PIPE", value = var.pipe }
      ]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-region        = var.aws_region
          awslogs-group         = aws_cloudwatch_log_group.ingest_jobs.name
          awslogs-stream-prefix = "tenant_scheduler"
        }
      }
    }
  ])
}
