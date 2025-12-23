"""alter_tenants_client_id_notnull

Revision ID: 2d7af61e94c3
Revises: 6de398336b11
Create Date: 2025-12-23 09:59:27.758491

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2d7af61e94c3'
down_revision: Union[str, Sequence[str], None] = '6de398336b11'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE g_sw.tenants
        DROP FOREIGN KEY fk_tenants_customer,
        MODIFY COLUMN customer_id BIGINT NOT NULL;
        """
    )
    pass


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE g_sw.tenants
  MODIFY COLUMN customer_id BIGINT NULL;
        """
    )
    pass
