"""alter_tenants_add_db_host

Revision ID: a72603fa4819
Revises: 2d7af61e94c3
Create Date: 2025-12-23 12:49:03.549305

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a72603fa4819'
down_revision: Union[str, Sequence[str], None] = '2d7af61e94c3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE g_sw.tenants
  ADD COLUMN db_host VARCHAR(255) NULL AFTER schema_name;
        """
    )
    pass


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE g_sw.tenants
  DROP COLUMN db_host;
        """
    )
    pass
