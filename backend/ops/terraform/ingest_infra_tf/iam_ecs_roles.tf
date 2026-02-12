# -----------------------------
# ECS Task Assume Role Policy
# -----------------------------
data "aws_iam_policy_document" "ecs_tasks_assume_role" {
  statement {
    effect = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

# -----------------------------
# ECS Execution Role
# (Pull from ECR + write logs)
# -----------------------------
resource "aws_iam_role" "sentinelwaf_jobs_execution" {
  name               = "sentinelwaf-jobs-exec"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_assume_role.json
}

resource "aws_iam_role_policy_attachment" "sentinelwaf_jobs_execution_ecs_policy" {
  role       = aws_iam_role.sentinelwaf_jobs_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

# -----------------------------
# ECS Task Role
# (Permissions your container uses)
# -----------------------------
resource "aws_iam_role" "sentinelwaf_jobs_task" {
  name               = "sentinelwaf-jobs-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_assume_role.json
}
