"""waf_flattened_create

Revision ID: d5704dc4a9b6
Revises: 667f18fed7f6
Create Date: 2025-12-16 06:48:40.162214

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd5704dc4a9b6'
down_revision: Union[str, Sequence[str], None] = '667f18fed7f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """CREATE TABLE `waf_flattened` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,

  `client_ip` varbinary(16) NOT NULL,

  `first_seen` datetime(6) NOT NULL,
  `last_seen` datetime(6) NOT NULL,

  `total_hits` int unsigned NOT NULL DEFAULT 0,
  `post_hits` int unsigned NOT NULL DEFAULT 0,
  `distinct_uri_count` int unsigned NOT NULL DEFAULT 0,

  `allow_count` int unsigned NOT NULL DEFAULT 0,
  `block_count` int unsigned NOT NULL DEFAULT 0,
  `count_count` int unsigned NOT NULL DEFAULT 0,

  `top_uri` varchar(2048) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `top_uri_hits` int unsigned NOT NULL DEFAULT 0,

  `country_code` char(2) COLLATE utf8mb4_unicode_ci DEFAULT NULL,

  `updated_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),

  PRIMARY KEY (`id`),

  UNIQUE KEY `uq_waf_flattened_client_ip` (`client_ip`),

  KEY `idx_waf_flattened_last_seen` (`last_seen`),
  KEY `idx_waf_flattened_first_last` (`first_seen`, `last_seen`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
        """
    )
    pass


def downgrade() -> None:
    op.execute(
        """DROP TABLE IF EXISTS `waf_flattened`;      
        """
    )
    pass
