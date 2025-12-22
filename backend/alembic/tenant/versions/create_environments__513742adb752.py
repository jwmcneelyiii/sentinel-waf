"""create_environments

Revision ID: 513742adb752
Revises: d637d731be85
Create Date: 2025-12-22 08:54:59.185624

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '513742adb752'
down_revision: Union[str, Sequence[str], None] = 'd637d731be85'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE `environments` (
  `id` int NOT NULL,
  `slug` varchar(64) DEFAULT NULL,
  `is_active` tinyint(1) NOT NULL DEFAULT '1',

  -- AWS / ingest configuration
  `aws_region` varchar(32) NOT NULL,
  `waf_s3_bucket` varchar(255) NOT NULL,
  `waf_s3_prefix_template` varchar(512) NOT NULL,
  /*
    Example prefix template:
      AWSLogs/WAF/{yyyy}/{mm}/{dd}/{hh}/

    Required tokens:
      {yyyy} 4-digit year
      {mm}   2-digit month
      {dd}   2-digit day
      {hh}   2-digit hour (UTC)
  */

  -- Audit
  `created_at_utc` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `updated_at_utc` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),

  PRIMARY KEY (`id`),
  KEY `idx_environments_is_active` (`is_active`)
) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;
        """
    )
    pass


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE `environments`;
        """
    )
    pass
