import os


# -----------------------
# Static config (edit freely)
# -----------------------

PIPE = "dev"

os.environ["AWS_REGION"] = "us-west-2"
os.environ["AWS_DEFAULT_REGION"] = "us-west-2"

ECS_CLUSTER = "ingest-dev"
TENANT_RUN_TASK_DEFINITION = "ingest-tenant-run-dev"
TENANT_RUN_CONTAINER_NAME = "ingest"
TENANT_RUN_SUBNET_IDS = "subnet-09bb5c7ce5e749add,subnet-0c6dd7f333f9894a3,subnet-0bb19cb9a93ebb987,subnet-06012ebc630a2d3d7"
TENANT_RUN_SECURITY_GROUP_IDS = "sg-0c5e4b93639441148,sg-04ff90e893af5d885"
TENANT_RUN_ASSIGN_PUBLIC_IP = "1"


# -----------------------
# Env injection
# -----------------------

os.environ["PIPE"] = PIPE

os.environ["ECS_CLUSTER"] = ECS_CLUSTER
os.environ["TENANT_RUN_TASK_DEFINITION"] = TENANT_RUN_TASK_DEFINITION
os.environ["TENANT_RUN_CONTAINER_NAME"] = TENANT_RUN_CONTAINER_NAME
os.environ["TENANT_RUN_SUBNET_IDS"] = TENANT_RUN_SUBNET_IDS
os.environ["TENANT_RUN_SECURITY_GROUP_IDS"] = TENANT_RUN_SECURITY_GROUP_IDS
os.environ["TENANT_RUN_ASSIGN_PUBLIC_IP"] = TENANT_RUN_ASSIGN_PUBLIC_IP

from backend.jobs import tenant_scheduler

if __name__ == "__main__":
    raise SystemExit(tenant_scheduler.main())
