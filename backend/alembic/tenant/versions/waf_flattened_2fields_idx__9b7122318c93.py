"""waf_flattened_2fields_idx

Revision ID: 9b7122318c93
Revises: faaf87efad66
Create Date: 2025-12-16 05:53:37.688987

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9b7122318c93'
down_revision: Union[str, Sequence[str], None] = 'faaf87efad66'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE waf_raw
        ADD COLUMN host VARCHAR(255) NULL AFTER http_method,
        ADD COLUMN event_hash BINARY(32) NOT NULL,
        ADD UNIQUE INDEX uq_waf_raw_event_hash (event_hash),
        ADD INDEX idx_waf_raw_host (host);
        """
    )
    pass


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE waf_raw
        DROP INDEX uq_waf_raw_event_hash,
        DROP INDEX idx_waf_raw_host,
        DROP COLUMN event_hash,
        DROP COLUMN host;
        """
    )
    pass
