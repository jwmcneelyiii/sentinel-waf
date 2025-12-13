"""add status to tutorial_widget

Revision ID: 6262bce29912
Revises: 62b0b99185cc
Create Date: 2025-12-13 06:26:06.651194

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6262bce29912'
down_revision: Union[str, Sequence[str], None] = '62b0b99185cc'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    op.execute("""
        ALTER TABLE tutorial_widget
        ADD COLUMN status VARCHAR(20) NOT NULL DEFAULT 'new';
    """)

def downgrade():
    op.execute("""
        ALTER TABLE tutorial_widget
        DROP COLUMN status;
    """)
