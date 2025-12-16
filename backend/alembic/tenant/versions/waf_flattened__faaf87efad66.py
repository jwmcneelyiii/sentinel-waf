"""waf_flattened

Revision ID: faaf87efad66
Revises: e379fe646eae
Create Date: 2025-12-15 21:57:55.105056

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'faaf87efad66'
down_revision: Union[str, Sequence[str], None] = 'e379fe646eae'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE waf_raw (
            id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,

            -- timing
            log_timestamp DATETIME(6) NOT NULL,
            ingested_at   DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),

            -- request identity
            client_ip    VARBINARY(16) NOT NULL,
            http_method  VARCHAR(10)   NOT NULL,
            uri          VARCHAR(2048) NOT NULL,
            user_agent   VARCHAR(1024) NULL,

            -- WAF context
            rule_id      VARCHAR(128)  NULL,
            action       VARCHAR(32)   NOT NULL,   -- ALLOW | BLOCK | COUNT
            country_code CHAR(2)       NULL,

            -- full original event (compressed later if needed)
            raw_json     JSON NOT NULL,

            PRIMARY KEY (id),
            KEY idx_client_ip (client_ip),
            KEY idx_log_timestamp (log_timestamp),
            KEY idx_action (action)
        ) ENGINE=InnoDB
          DEFAULT CHARSET=utf8mb4
          COLLATE=utf8mb4_unicode_ci;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS waf_raw;
        """
    )
