"""waf_recommendations_create

Revision ID: 00e7f0f27b30
Revises: d5704dc4a9b6
Create Date: 2025-12-16 06:51:44.756739

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '00e7f0f27b30'
down_revision: Union[str, Sequence[str], None] = 'd5704dc4a9b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """CREATE TABLE `waf_recommendations` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,

  `target_type` varchar(32) COLLATE utf8mb4_unicode_ci NOT NULL,     -- 'ip_set' | 'regex_pattern_set'
  `target_value` varchar(2048) COLLATE utf8mb4_unicode_ci NOT NULL,  -- '1.2.3.4/32' or a regex string

  `reason` varchar(2048) COLLATE utf8mb4_unicode_ci NOT NULL,
  `severity` tinyint unsigned NOT NULL DEFAULT 3,
  `confidence` tinyint unsigned NOT NULL DEFAULT 3,
  `evidence_json` json DEFAULT NULL,

  `first_seen` datetime(6) DEFAULT NULL,
  `last_seen` datetime(6) DEFAULT NULL,

  `client_ip` varbinary(16) DEFAULT NULL,
  `user_agent_hash` binary(32) DEFAULT NULL,

  `status` varchar(32) COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'new',
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),

  `approved_at` datetime(6) DEFAULT NULL,
  `approved_by` varchar(128) COLLATE utf8mb4_unicode_ci DEFAULT NULL,

  `applied_at` datetime(6) DEFAULT NULL,
  `apply_attempts` int unsigned NOT NULL DEFAULT 0,
  `last_error` varchar(2048) COLLATE utf8mb4_unicode_ci DEFAULT NULL,

  PRIMARY KEY (`id`),

  KEY `idx_recs_status_created` (`status`, `created_at`),
  KEY `idx_recs_target` (`target_type`, `target_value`(256)),
  KEY `idx_recs_client_ip` (`client_ip`),
  KEY `idx_recs_last_seen` (`last_seen`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""
    )
    pass


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS `waf_recommendations`;
        """
    )
    pass
