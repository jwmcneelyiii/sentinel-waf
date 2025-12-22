"""create_ingest_hours

Revision ID: d637d731be85
Revises: d88940486672
Create Date: 2025-12-21 21:58:19.166733

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd637d731be85'
down_revision: Union[str, Sequence[str], None] = 'd88940486672'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE ingest_hours (
  environment_id      INT NOT NULL,

  -- Hour window being ingested (UTC, truncated to top of hour)
  hour_utc            DATETIME NOT NULL,

  -- Ingest lifecycle state for this hour
  status              ENUM(
                        'started',
                        'complete',
                        'partial',
                        'error'
                      ) NOT NULL,

  attempt_count       INT NOT NULL DEFAULT 0,

  -- Object-level visibility
  objects_seen        INT NOT NULL DEFAULT 0,
  objects_ok          INT NOT NULL DEFAULT 0,
  objects_failed      INT NOT NULL DEFAULT 0,

  -- Record / row-level visibility
  records_seen        INT NOT NULL DEFAULT 0,
  records_parsed_ok   INT NOT NULL DEFAULT 0,
  records_skipped     INT NOT NULL DEFAULT 0,
  rows_written        INT NOT NULL DEFAULT 0,

  -- Last failure context (short + human-readable)
  last_error_kind     VARCHAR(40) DEFAULT NULL,
  last_error_msg      VARCHAR(500) DEFAULT NULL,

  -- Timing
  started_at_utc      DATETIME(6) DEFAULT NULL,
  finished_at_utc     DATETIME(6) DEFAULT NULL,
  updated_at_utc      DATETIME(6) NOT NULL,

  PRIMARY KEY (environment_id, hour_utc),
  KEY idx_status_updated (status, updated_at_utc)

) ENGINE=InnoDB;
        """
    )
    pass


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE ingest_hours;
        """
    )
    pass
