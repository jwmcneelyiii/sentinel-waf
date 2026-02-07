"""alter_tenants_add_exID

Revision ID: a4072cb6a04b
Revises: c8c49066f84b
Create Date: 2026-02-06 05:10:07.416174

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a4072cb6a04b'
down_revision: Union[str, Sequence[str], None] = 'c8c49066f84b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE g_sw.tenants
        ADD COLUMN externalID VARCHAR(255) NULL;
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE g_sw.tenants
        DROP COLUMN externalID;
    """)
