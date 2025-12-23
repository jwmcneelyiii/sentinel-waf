"""create_run_usage

Revision ID: 7dacfc49d1c7
Revises: 255b34b939b9
Create Date: 2025-12-23 07:27:28.996054

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7dacfc49d1c7'
down_revision: Union[str, Sequence[str], None] = '255b34b939b9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS g_sw.run_usage (
  usage_id                BIGINT NOT NULL AUTO_INCREMENT,

  -- Who
  customer_id             BIGINT NOT NULL,
  tenant_slug             VARCHAR(64) NOT NULL,
  environment_id          BIGINT NULL,

  -- Correlation: one pipeline run (per env per tick) can produce multiple stage rows
  pipeline_run_id         BINARY(16) NOT NULL,

  -- What
  stage                   ENUM('connectivity','ingest','rollup','ai','apply') NOT NULL,
  exit_code               SMALLINT NOT NULL,
  error_kind              VARCHAR(40) NULL,
  error_msg               VARCHAR(500) NULL,

  -- When
  started_at_utc          DATETIME(6) NOT NULL,
  finished_at_utc         DATETIME(6) NOT NULL,
  duration_ms             INT UNSIGNED NOT NULL,

  -- Where / capacity (what you control; maps well to cost)
  task_vcpu               DECIMAL(4,2) NULL,     -- e.g. 0.25, 0.5, 1.0, 2.0
  task_mem_mb             INT UNSIGNED NULL,     -- e.g. 512, 1024, 2048, 4096

  -- Work counters (MVP)
  s3_objects              INT UNSIGNED NOT NULL DEFAULT 0,
  s3_bytes                BIGINT UNSIGNED NOT NULL DEFAULT 0,
  records_seen            INT UNSIGNED NOT NULL DEFAULT 0,
  records_parsed_ok       INT UNSIGNED NOT NULL DEFAULT 0,
  rows_written            INT UNSIGNED NOT NULL DEFAULT 0,

  -- Optional context (handy immediately, cheap)
  cluster_id              VARCHAR(32) NULL,
  run_id                  CHAR(36) NULL,        -- your runner run_id (uuid string) for log correlation

  created_at_utc          DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),

  PRIMARY KEY (usage_id),

  KEY idx_run_usage_customer_time (customer_id, started_at_utc),
  KEY idx_run_usage_tenant_time   (tenant_slug, started_at_utc),
  KEY idx_run_usage_pipeline      (pipeline_run_id),
  KEY idx_run_usage_stage_time    (stage, started_at_utc),

  CONSTRAINT fk_run_usage_customer
    FOREIGN KEY (customer_id) REFERENCES g_sw.customers(customer_id)
      ON DELETE RESTRICT
      ON UPDATE RESTRICT
) ENGINE=InnoDB;
        """
    )
    pass


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE g_sw.run_usage;
        """
    )
    pass
