"""create_tenant_jobs

Revision ID: 47aa817b9c62
Revises: c7781c4839b2
Create Date: 2025-12-25 13:26:40.752085

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '47aa817b9c62'
down_revision: Union[str, Sequence[str], None] = 'c7781c4839b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE tenant_jobs (
  id BIGINT NOT NULL AUTO_INCREMENT,

  tenant_id BIGINT NOT NULL,
  job_type VARCHAR(64) NOT NULL,

  status ENUM('queued','running','succeeded','failed')
    NOT NULL DEFAULT 'queued',

  try_count INT NOT NULL DEFAULT 0,

  run_id VARCHAR(36) NULL,
  lease_expires_at_utc DATETIME(6) NULL,

  created_at_utc  DATETIME(6) NOT NULL,
  started_at_utc  DATETIME(6) NULL,
  finished_at_utc DATETIME(6) NULL,
  run_ms INT NULL,

  error_kind VARCHAR(40) NULL,
  error_msg  VARCHAR(500) NULL,

  comments TEXT NULL,

  updated_at_utc DATETIME(6) NOT NULL,

  PRIMARY KEY (id),

  KEY idx_jobs_pick (tenant_id, status),
  KEY idx_jobs_lease (lease_expires_at_utc),
  KEY idx_jobs_runid (run_id)
) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;
        """
    )
    pass


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE tenant_jobs;
        """
    )
    pass
