"""alter_tenants_add_db_host_not_null

Revision ID: ed59d9fc6eaf
Revises: a72603fa4819
Create Date: 2025-12-23 13:14:03.885432

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ed59d9fc6eaf'
down_revision: Union[str, Sequence[str], None] = 'a72603fa4819'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE g_sw.tenants
  MODIFY COLUMN db_host VARCHAR(255) NOT NULL,
  DROP COLUMN cluster_id,
  ADD KEY idx_tenants_db_host (db_host);
        """
    )
    pass


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE g_sw.tenants
  MODIFY COLUMN db_host VARCHAR(255) NULL,
  ADD COLUMN cluster_id VARCHAR(32),
  DROP KEY idx_tenants_db_host;
        """
    )
    pass
