variable "aws_region" { type = string }
variable "pipe" { type = string } # dev|stg|prd

variable "ecr_image" { type = string } # "<acct>.dkr.ecr.../sentinelwaf-jobs:dev"

variable "task_execution_role_arn" { type = string }
variable "task_role_arn" { type = string }

variable "log_group_name" { type = string }
