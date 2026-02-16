variable "aws_region" { type = string }
variable "pipe" { type = string } # dev|stg|prd

variable "ecr_image" { type = string } # "<acct>.dkr.ecr.../sentinelwaf-jobs:dev"

# These are legacy module inputs. We now wire roles directly from aws_iam_role resources.
variable "task_execution_role_arn" {
  type    = string
  default = null
}
variable "task_role_arn" {
  type    = string
  default = null
}

variable "log_group_name" { type = string }
