"""waf_actions_create

Revision ID: d88940486672
Revises: 00e7f0f27b30
Create Date: 2025-12-16 06:57:41.106562

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd88940486672'
down_revision: Union[str, Sequence[str], None] = '00e7f0f27b30'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """CREATE TABLE `waf_actions` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,

  `recommendation_id` bigint unsigned DEFAULT NULL,

  `action_type` varchar(64) COLLATE utf8mb4_unicode_ci NOT NULL,     -- 'ip_set_add' | 'regex_add' | etc
  `target_type` varchar(32) COLLATE utf8mb4_unicode_ci NOT NULL,     -- 'ip_set' | 'regex_pattern_set'
  `target_value` varchar(2048) COLLATE utf8mb4_unicode_ci NOT NULL,  -- ip/cidr or regex

  `status` varchar(32) COLLATE utf8mb4_unicode_ci NOT NULL,          -- 'success' | 'failed'
  `attempt` int unsigned NOT NULL DEFAULT 1,

  `resource_id` varchar(128) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `resource_arn` varchar(512) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `aws_request_id` varchar(128) COLLATE utf8mb4_unicode_ci DEFAULT NULL,

  `error_message` varchar(2048) COLLATE utf8mb4_unicode_ci DEFAULT NULL,

  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),

  PRIMARY KEY (`id`),

  KEY `idx_actions_created_at` (`created_at`),
  KEY `idx_actions_recommendation_id` (`recommendation_id`),
  KEY `idx_actions_status_created` (`status`, `created_at`),
  KEY `idx_actions_target` (`target_type`, `target_value`(256))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
        """
    )
    pass


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS `waf_actions`;
        """
    )
    pass
