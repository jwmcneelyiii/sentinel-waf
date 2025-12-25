"""alter_tenants_schedule_and_db_profile

Revision ID: c7781c4839b2
Revises: ed59d9fc6eaf
Create Date: 2025-12-25 07:41:11.532971

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c7781c4839b2'
down_revision: Union[str, Sequence[str], None] = 'ed59d9fc6eaf'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE g_sw.tenants
  CHANGE COLUMN db_host db_profile VARCHAR(32) NOT NULL,
  ADD COLUMN schedule_cron VARCHAR(64) NOT NULL
    DEFAULT '0 * * * *'
    COMMENT 'Cron expression evaluated in UTC'
    AFTER is_active;
        """
    )
    pass


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE g_sw.tenants
  CHANGE COLUMN db_profile db_host VARCHAR(32) NOT NULL,
  DROP COLUMN schedule_cron;
        """
    )
    pass
