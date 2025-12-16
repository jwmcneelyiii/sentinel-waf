"""create_waf_rollups_ip

Revision ID: 1f73c698fbcb
Revises: 9b7122318c93
Create Date: 2025-12-16 06:26:17.213914

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '1f73c698fbcb'
down_revision: Union[str, Sequence[str], None] = '9b7122318c93'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """CREATE TABLE `waf_rollups_ip` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,

  `window_start` datetime(6) NOT NULL,
  `window_end` datetime(6) NOT NULL,

  `client_ip` varbinary(16) NOT NULL,

  `total_hits` int unsigned NOT NULL DEFAULT 0,
  `post_hits` int unsigned NOT NULL DEFAULT 0,
  `distinct_uri_count` int unsigned NOT NULL DEFAULT 0,

  `allow_count` int unsigned NOT NULL DEFAULT 0,
  `block_count` int unsigned NOT NULL DEFAULT 0,
  `count_count` int unsigned NOT NULL DEFAULT 0,

  `top_uri` varchar(2048) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `top_uri_hits` int unsigned NOT NULL DEFAULT 0,

  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),

  PRIMARY KEY (`id`),

  UNIQUE KEY `uq_rollups_ip_window_ip` (`window_start`, `window_end`, `client_ip`),

  KEY `idx_rollups_ip_window_start` (`window_start`),
  KEY `idx_rollups_ip_client_ip` (`client_ip`),
  KEY `idx_rollups_ip_window_ip` (`window_start`, `client_ip`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
        """
    )
    pass


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS `waf_rollups_ip`;
        """
    )
    pass
