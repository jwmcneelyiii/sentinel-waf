"""rename waf_rollups_to_waf_flattened_ip_bursts

Revision ID: 667f18fed7f6
Revises: 1f73c698fbcb
Create Date: 2025-12-16 06:38:04.023986

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '667f18fed7f6'
down_revision: Union[str, Sequence[str], None] = '1f73c698fbcb'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """RENAME TABLE waf_rollups_ip TO waf_flattened_ip_bursts;
        """
    )
    pass


def downgrade() -> None:
    op.execute(
        """RENAME TABLE waf_flattened_ip_bursts TO waf_rollups_ip;
        """
    )
    pass
