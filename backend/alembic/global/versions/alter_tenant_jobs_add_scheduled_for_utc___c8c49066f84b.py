"""alter_tenant_jobs_add_scheduled_for_utc_unique_index

Revision ID: c8c49066f84b
Revises: 47aa817b9c62
Create Date: 2025-12-28 19:23:53.018844

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c8c49066f84b'
down_revision: Union[str, Sequence[str], None] = '47aa817b9c62'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE g_sw.tenant_jobs
  ADD COLUMN scheduled_for_utc DATETIME(6) NOT NULL,
  ADD UNIQUE KEY uq_tenant_jobs_scheduled (tenant_id, job_type, scheduled_for_utc);
        """
    )
    pass


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE g_sw.tenant_jobs
  DROP INDEX uq_tenant_jobs_scheduled,
  DROP COLUMN scheduled_for_utc;
        """
    )
    pass
